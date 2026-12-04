"""PRISM-SHIELD cryptographic laboratory service.

Implementation: `cryptography` (pyca) 50.x backed by OpenSSL, which provides ML-KEM (FIPS 203)
parameter sets 768 and 1024 and ML-DSA (FIPS 204) parameter sets 44, 65 and 87. ML-KEM-512 is
not exposed by this library version; requests for it are explicitly rejected and recorded.

Key material handling:
* Private keys / decapsulation keys are serialised (raw seed form) and encrypted with AES-256-GCM
  under a keystore master key from PRISM_KEYSTORE_KEY (base64, 32 bytes). They are written only to
  the keystore directory and are never returned by any API, logged, or exported.
* If PRISM_KEYSTORE_KEY is absent, an ephemeral per-process key is generated and the keystore is
  reported as EPHEMERAL (keys become unusable after restart) — this is surfaced at startup.
* ML-KEM shared secrets exist only in memory during a test and are compared, then discarded.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import threading
import time
import tracemalloc
from pathlib import Path
from typing import Any

import cryptography
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy.orm import Session

from ..config import settings
from ..models import CryptographicKey, SignatureRecord, utcnow, new_id

IMPLEMENTATION = f"pyca/cryptography {cryptography.__version__} (OpenSSL backend)"

ML_DSA = {"44": (mldsa.MLDSA44PrivateKey, mldsa.MLDSA44PublicKey),
          "65": (mldsa.MLDSA65PrivateKey, mldsa.MLDSA65PublicKey),
          "87": (mldsa.MLDSA87PrivateKey, mldsa.MLDSA87PublicKey)}
ML_KEM = {"768": (mlkem.MLKEM768PrivateKey, mlkem.MLKEM768PublicKey),
          "1024": (mlkem.MLKEM1024PrivateKey, mlkem.MLKEM1024PublicKey)}
UNSUPPORTED = {("ML-KEM", "512"): "ML-KEM-512 is not exposed by the selected library version (pyca/cryptography 50.x)."}

ALGORITHMS = [
    {"algorithm": "ML-KEM", "parameter_set": "512", "standard": "FIPS 203", "function": "Key encapsulation (shared secret establishment)",
     "nist_security_category": 1, "supported": False, "note": UNSUPPORTED[("ML-KEM", "512")]},
    {"algorithm": "ML-KEM", "parameter_set": "768", "standard": "FIPS 203", "function": "Key encapsulation (shared secret establishment)",
     "nist_security_category": 3, "supported": True},
    {"algorithm": "ML-KEM", "parameter_set": "1024", "standard": "FIPS 203", "function": "Key encapsulation (shared secret establishment)",
     "nist_security_category": 5, "supported": True},
    {"algorithm": "ML-DSA", "parameter_set": "44", "standard": "FIPS 204", "function": "Digital signature", "nist_security_category": 2, "supported": True},
    {"algorithm": "ML-DSA", "parameter_set": "65", "standard": "FIPS 204", "function": "Digital signature", "nist_security_category": 3, "supported": True},
    {"algorithm": "ML-DSA", "parameter_set": "87", "standard": "FIPS 204", "function": "Digital signature", "nist_security_category": 5, "supported": True},
    {"algorithm": "AES-GCM", "parameter_set": "256", "standard": "SP 800-38D", "function": "Authenticated symmetric encryption", "supported": True},
    {"algorithm": "HKDF", "parameter_set": "SHA-384", "standard": "SP 800-56C / RFC 5869", "function": "Key derivation", "supported": True},
    {"algorithm": "SHA-2", "parameter_set": "384/512", "standard": "FIPS 180-4", "function": "Cryptographic hashing", "supported": True},
]


class CryptoError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class Keystore:
    def __init__(self, directory: Path, master_b64: str | None):
        self.dir = directory
        self._lock = threading.Lock()
        if master_b64:
            key = base64.b64decode(master_b64)
            if len(key) != 32:
                raise ValueError("PRISM_KEYSTORE_KEY must decode to 32 bytes")
            self.mode = "PERSISTENT"
        else:
            key = AESGCM.generate_key(256)
            self.mode = "EPHEMERAL"
        self._aead = AESGCM(key)

    def put(self, ref: str, secret: bytes, aad: bytes) -> None:
        nonce = os.urandom(12)
        blob = nonce + self._aead.encrypt(nonce, secret, aad)
        self.dir.mkdir(parents=True, exist_ok=True)
        p = self.dir / f"{ref}.sealed"
        with self._lock:
            p.write_bytes(blob)
            os.chmod(p, 0o600)

    def get(self, ref: str, aad: bytes) -> bytes:
        p = self.dir / f"{ref}.sealed"
        if not p.exists():
            raise CryptoError("KEY_MATERIAL_MISSING", "Private key material for this reference is not present in the keystore.")
        blob = p.read_bytes()
        try:
            return self._aead.decrypt(blob[:12], blob[12:], aad)
        except InvalidTag:
            raise CryptoError("KEYSTORE_UNSEAL_FAILED", "Keystore entry could not be unsealed (wrong master key or tampered entry).")


_keystore: Keystore | None = None


def keystore() -> Keystore:
    global _keystore
    if _keystore is None:
        _keystore = Keystore(settings.keystore_dir, settings.keystore_key_b64)
    return _keystore


def sha384(b: bytes) -> str:
    return hashlib.sha384(b).hexdigest()


def fingerprint(pub: bytes) -> str:
    return "SHA384:" + sha384(pub)[:48]


def _raw_pub(pk) -> bytes:
    return pk.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def _check_supported(algorithm: str, ps: str) -> None:
    if (algorithm, ps) in UNSUPPORTED:
        raise CryptoError("UNSUPPORTED_ALGORITHM", UNSUPPORTED[(algorithm, ps)])
    if algorithm == "ML-DSA" and ps in ML_DSA:
        return
    if algorithm == "ML-KEM" and ps in ML_KEM:
        return
    raise CryptoError("UNSUPPORTED_ALGORITHM", f"Algorithm {algorithm}-{ps} is not registered in this laboratory.")


def generate_key(db: Session, algorithm: str, parameter_set: str, usage: str, owner_id: str, valid_days: int = 365) -> CryptographicKey:
    _check_supported(algorithm, parameter_set)
    if algorithm == "ML-DSA":
        sk = ML_DSA[parameter_set][0].generate()
    else:
        sk = ML_KEM[parameter_set][0].generate()
    pub = _raw_pub(sk.public_key())
    seed = sk.private_bytes_raw()
    kid = new_id("KEY")
    ref = f"ks-{kid.lower()}"
    keystore().put(ref, seed, aad=f"{kid}|{algorithm}|{parameter_set}".encode())
    del seed
    now = utcnow()
    k = CryptographicKey(id=kid, algorithm=algorithm, parameter_set=parameter_set,
                         standard_reference="FIPS 204" if algorithm == "ML-DSA" else "FIPS 203", usage=usage, owner_id=owner_id,
                         created_at=now, expires_at=now + dt.timedelta(days=valid_days),
                         storage_reference=f"keystore:{ref} ({keystore().mode})", lifecycle_status="active",
                         public_key_fingerprint=fingerprint(pub), public_key_size=len(pub),
                         public_key_b64=base64.b64encode(pub).decode(), implementation=IMPLEMENTATION,
                         history=[{"at": now.isoformat(), "event": "generated", "by": owner_id}])
    db.add(k)
    db.flush()
    return k


def _private(k: CryptographicKey):
    ref = k.storage_reference.split(":", 1)[1].split(" ", 1)[0]
    seed = keystore().get(ref, aad=f"{k.id}|{k.algorithm}|{k.parameter_set}".encode())
    if k.algorithm == "ML-DSA":
        return ML_DSA[k.parameter_set][0].from_seed_bytes(seed)
    return ML_KEM[k.parameter_set][0].from_seed_bytes(seed)


def _public(k: CryptographicKey):
    raw = base64.b64decode(k.public_key_b64)
    if k.algorithm == "ML-DSA":
        return ML_DSA[k.parameter_set][1].from_public_bytes(raw)
    return ML_KEM[k.parameter_set][1].from_public_bytes(raw)


def effective_status(k: CryptographicKey) -> str:
    if k.lifecycle_status == "active" and k.expires_at and k.expires_at <= utcnow():
        return "expired"
    return k.lifecycle_status


def key_public_dict(k: CryptographicKey) -> dict[str, Any]:
    return {"id": k.id, "algorithm": k.algorithm, "parameter_set": k.parameter_set, "standard_reference": k.standard_reference,
            "usage": k.usage, "owner_id": k.owner_id, "created_at": k.created_at, "expires_at": k.expires_at,
            "storage_reference": k.storage_reference, "lifecycle_status": effective_status(k),
            "public_key_fingerprint": k.public_key_fingerprint, "public_key_size": k.public_key_size,
            "policy_reference": k.policy_reference, "implementation": k.implementation, "history": k.history}


def sign_bytes(db: Session, key_id: str | None, message: bytes, subject: str, actor_id: str, artifact_id: str | None = None) -> SignatureRecord:
    if not key_id:
        raise CryptoError("MISSING_KEY_REFERENCE", "No signing key reference supplied; operation blocked.")
    k = db.get(CryptographicKey, key_id)
    if k is None:
        raise CryptoError("MISSING_KEY_REFERENCE", f"Key {key_id} is not registered; operation blocked.")
    if k.algorithm != "ML-DSA":
        raise CryptoError("WRONG_KEY_TYPE", "Signing requires an ML-DSA key; ML-KEM keys establish shared secrets and cannot sign.")
    st = effective_status(k)
    if st != "active":
        raise CryptoError("KEY_NOT_ACTIVE", f"Key {key_id} is {st}; signing rejected by policy.")
    sk = _private(k)
    t0 = time.perf_counter()
    sig = sk.sign(message)
    ms = (time.perf_counter() - t0) * 1000
    rec = SignatureRecord(id=new_id("SIG"), artifact_id=artifact_id, subject_description=subject, key_id=k.id, algorithm="ML-DSA",
                          parameter_set=k.parameter_set, message_sha384=sha384(message), signature_b64=base64.b64encode(sig).decode(),
                          signature_size=len(sig), created_by=actor_id, sign_time_ms=ms)
    db.add(rec)
    db.flush()
    return rec


def verify_bytes(k: CryptographicKey | None, message: bytes, signature_b64: str, *, enforce_status: bool = True) -> dict[str, Any]:
    """Verify an ML-DSA signature. Returns a structured outcome; never raises for verification failure."""
    t0 = time.perf_counter()
    if k is None:
        return {"outcome": "BLOCKED", "reason": "MISSING_KEY_REFERENCE", "detail": "Verification key not registered.", "time_ms": 0.0}
    if k.algorithm != "ML-DSA":
        return {"outcome": "REJECTED", "reason": "WRONG_KEY_TYPE", "detail": "ML-KEM keys cannot verify signatures.", "time_ms": 0.0}
    st = effective_status(k)
    if enforce_status and st in ("revoked",):
        return {"outcome": "REJECTED", "reason": "KEY_REVOKED", "detail": f"Key {k.id} is revoked.", "time_ms": 0.0}
    if enforce_status and st == "expired":
        return {"outcome": "REJECTED", "reason": "KEY_EXPIRED", "detail": f"Key {k.id} expired at {k.expires_at}.", "time_ms": 0.0}
    try:
        sig = base64.b64decode(signature_b64, validate=True)
    except Exception:
        return {"outcome": "REJECTED", "reason": "INVALID_SIGNATURE_FORMAT", "detail": "Signature is not valid base64.", "time_ms": 0.0}
    expected = {"44": 2420, "65": 3309, "87": 4627}[k.parameter_set]
    if len(sig) != expected:
        return {"outcome": "REJECTED", "reason": "INVALID_SIGNATURE_FORMAT",
                "detail": f"Signature length {len(sig)} B does not match ML-DSA-{k.parameter_set} ({expected} B).", "time_ms": 0.0}
    try:
        _public(k).verify(sig, message)
        ok = True
    except InvalidSignature:
        ok = False
    ms = (time.perf_counter() - t0) * 1000
    if ok:
        return {"outcome": "VALID", "reason": "SIGNATURE_VERIFIED", "time_ms": ms,
                "detail": "Signature verifies for the supplied message and public key. This does not establish physical accuracy, authorisation or safety."}
    return {"outcome": "INVALID", "reason": "SIGNATURE_MISMATCH", "time_ms": ms,
            "detail": "Signature does not verify: the artifact was modified or a different key was used."}


def kem_roundtrip(k: CryptographicKey) -> dict[str, Any]:
    """(K, c) <- Encaps(ek); K' <- Decaps(dk, c); report K == K' without revealing K."""
    if k.algorithm != "ML-KEM":
        raise CryptoError("WRONG_KEY_TYPE", "Encapsulation requires an ML-KEM key.")
    st = effective_status(k)
    if st != "active":
        raise CryptoError("KEY_NOT_ACTIVE", f"Key {k.id} is {st}.")
    ek = _public(k)
    t0 = time.perf_counter()
    K, c = ek.encapsulate()
    t1 = time.perf_counter()
    K2 = _private(k).decapsulate(c)
    t2 = time.perf_counter()
    match = K == K2
    out = {"shared_secret_match": match, "ciphertext_size": len(c), "shared_secret_size": len(K),
           "encapsulation_key_size": k.public_key_size, "encaps_ms": (t1 - t0) * 1000, "decaps_ms": (t2 - t1) * 1000,
           "note": "Shared secret material is never displayed, logged or stored."}
    del K, K2
    return out


def hybrid_encrypt(k: CryptographicKey, plaintext: bytes, aad: bytes) -> dict[str, Any]:
    """KEM-DEM: ML-KEM shared secret -> HKDF-SHA384 -> AES-256-GCM. Returns an envelope (no secrets)."""
    ek = _public(k)
    K, c = ek.encapsulate()
    key = HKDF(algorithm=hashes.SHA384(), length=32, salt=None, info=b"PRISM-LAB KEM-DEM v1").derive(K)
    del K
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plaintext, aad)
    return {"kem_key_id": k.id, "kem": f"ML-KEM-{k.parameter_set}", "kdf": "HKDF-SHA384", "aead": "AES-256-GCM",
            "kem_ciphertext_b64": base64.b64encode(c).decode(), "nonce_b64": base64.b64encode(nonce).decode(),
            "aad_b64": base64.b64encode(aad).decode(), "ciphertext_b64": base64.b64encode(ct).decode()}


def hybrid_decrypt(k: CryptographicKey, env: dict[str, Any]) -> bytes:
    try:
        c = base64.b64decode(env["kem_ciphertext_b64"])
        K = _private(k).decapsulate(c)
    except CryptoError:
        raise
    except Exception:
        raise CryptoError("DECAPSULATION_FAILED", "Encapsulated key could not be processed.")
    key = HKDF(algorithm=hashes.SHA384(), length=32, salt=None, info=b"PRISM-LAB KEM-DEM v1").derive(K)
    del K
    try:
        return AESGCM(key).decrypt(base64.b64decode(env["nonce_b64"]), base64.b64decode(env["ciphertext_b64"]),
                                   base64.b64decode(env["aad_b64"]))
    except InvalidTag:
        raise CryptoError("DECRYPTION_FAILED", "Authenticated decryption failed: ciphertext, nonce, AAD or key mismatch. No plaintext released.")


def ensure_lab_signing_key(db: Session) -> CryptographicKey:
    k = db.query(CryptographicKey).filter(CryptographicKey.usage == "lab-artifact-signing",
                                          CryptographicKey.lifecycle_status == "active").order_by(CryptographicKey.created_at.desc()).first()
    if k is not None and effective_status(k) == "active":
        try:
            _private(k)
            return k
        except CryptoError:
            k.lifecycle_status = "retired"
            k.history = k.history + [{"at": utcnow().isoformat(), "event": "retired",
                                      "reason": "private material unavailable (ephemeral keystore restarted)"}]
            db.flush()
    k = generate_key(db, "ML-DSA", "65", "lab-artifact-signing", "system")
    db.commit()
    return k


def run_test_suite(db: Session, actor_id: str) -> dict[str, Any]:
    """FDD §39 cryptographic validation suite, executed for real against the library."""
    results: list[dict[str, Any]] = []

    def rec(test_id: str, name: str, expected: str, observed: str, passed: bool, **extra):
        results.append({"test_id": test_id, "name": name, "expected": expected, "observed": observed,
                        "result": "PASS" if passed else "FAIL", **extra})

    tracemalloc.start()
    msg = b"PRISM-LAB synthetic laboratory artifact v1\n" + os.urandom(64)
    for ps in ("44", "65", "87"):
        k = generate_key(db, "ML-DSA", ps, "crypto-test-suite", actor_id, valid_days=1)
        t0 = time.perf_counter()
        sr = sign_bytes(db, k.id, msg, f"test message ML-DSA-{ps}", actor_id)
        v = verify_bytes(k, msg, sr.signature_b64)
        rec(f"PQC-T01-{ps}", f"Valid signature verification (ML-DSA-{ps})", "VALID", v["outcome"], v["outcome"] == "VALID",
            sign_ms=round(sr.sign_time_ms, 3), verify_ms=round(v["time_ms"], 3), public_key_bytes=k.public_key_size,
            signature_bytes=sr.signature_size, total_ms=round((time.perf_counter() - t0) * 1000, 3))
        mod = bytearray(msg)
        mod[10] ^= 0x01
        v2 = verify_bytes(k, bytes(mod), sr.signature_b64)
        rec(f"PQC-T02-{ps}", f"Modified artifact rejected (ML-DSA-{ps})", "INVALID", v2["outcome"], v2["outcome"] == "INVALID")
        k_other = generate_key(db, "ML-DSA", ps, "crypto-test-suite", actor_id, valid_days=1)
        v3 = verify_bytes(k_other, msg, sr.signature_b64)
        rec(f"PQC-T03-{ps}", f"Incorrect verification key rejected (ML-DSA-{ps})", "INVALID", v3["outcome"], v3["outcome"] == "INVALID")
        k_other.lifecycle_status = "retired"
        k.lifecycle_status = "retired"
    k = generate_key(db, "ML-DSA", "65", "crypto-test-suite", actor_id, valid_days=1)
    sr = sign_bytes(db, k.id, msg, "format test", actor_id)
    v = verify_bytes(k, msg, "%%%not-base64%%%")
    rec("PQC-T04a", "Invalid signature format (encoding) rejected", "REJECTED/INVALID_SIGNATURE_FORMAT", f"{v['outcome']}/{v['reason']}",
        v["reason"] == "INVALID_SIGNATURE_FORMAT")
    v = verify_bytes(k, msg, base64.b64encode(base64.b64decode(sr.signature_b64)[:-5]).decode())
    rec("PQC-T04b", "Invalid signature format (truncated) rejected", "REJECTED/INVALID_SIGNATURE_FORMAT", f"{v['outcome']}/{v['reason']}",
        v["reason"] == "INVALID_SIGNATURE_FORMAT")
    # expired credential
    k.expires_at = utcnow() - dt.timedelta(seconds=1)
    db.flush()
    v = verify_bytes(k, msg, sr.signature_b64)
    rec("PQC-T05", "Expired credential rejected according to policy", "REJECTED/KEY_EXPIRED", f"{v['outcome']}/{v['reason']}",
        v["reason"] == "KEY_EXPIRED")
    try:
        sign_bytes(db, k.id, msg, "expired", actor_id)
        rec("PQC-T05b", "Signing with expired key blocked", "KEY_NOT_ACTIVE", "signed", False)
    except CryptoError as e:
        rec("PQC-T05b", "Signing with expired key blocked", "KEY_NOT_ACTIVE", e.code, e.code == "KEY_NOT_ACTIVE")
    k.lifecycle_status = "retired"
    # revoked
    k = generate_key(db, "ML-DSA", "44", "crypto-test-suite", actor_id, valid_days=1)
    sr = sign_bytes(db, k.id, msg, "revoked test", actor_id)
    k.lifecycle_status = "revoked"
    v = verify_bytes(k, msg, sr.signature_b64)
    rec("PQC-T06", "Revoked key verification rejected", "REJECTED/KEY_REVOKED", f"{v['outcome']}/{v['reason']}", v["reason"] == "KEY_REVOKED")
    # KEM + AEAD
    for ps in ("768", "1024"):
        kk = generate_key(db, "ML-KEM", ps, "crypto-test-suite", actor_id, valid_days=1)
        r = kem_roundtrip(kk)
        rec(f"PQC-T07-{ps}", f"ML-KEM-{ps} encapsulation/decapsulation K = K'", "MATCH", "MATCH" if r["shared_secret_match"] else "MISMATCH",
            r["shared_secret_match"], ciphertext_bytes=r["ciphertext_size"], encaps_key_bytes=r["encapsulation_key_size"],
            encaps_ms=round(r["encaps_ms"], 3), decaps_ms=round(r["decaps_ms"], 3))
        env = hybrid_encrypt(kk, msg, b"artifact:test")
        pt = hybrid_decrypt(kk, env)
        rec(f"PQC-T08-{ps}", f"Authenticated encryption round trip (ML-KEM-{ps} + HKDF-SHA384 + AES-256-GCM)", "PLAINTEXT_RECOVERED",
            "PLAINTEXT_RECOVERED" if pt == msg else "MISMATCH", pt == msg)
        bad = dict(env)
        ct = bytearray(base64.b64decode(env["ciphertext_b64"]))
        ct[3] ^= 0x80
        bad["ciphertext_b64"] = base64.b64encode(bytes(ct)).decode()
        try:
            hybrid_decrypt(kk, bad)
            rec(f"PQC-T09-{ps}", f"Modified encrypted artifact fails safely (ML-KEM-{ps})", "DECRYPTION_FAILED", "plaintext released", False)
        except CryptoError as e:
            rec(f"PQC-T09-{ps}", f"Modified encrypted artifact fails safely (ML-KEM-{ps})", "DECRYPTION_FAILED", e.code, e.code == "DECRYPTION_FAILED")
        kk.lifecycle_status = "retired"
    # unsupported algorithm / missing key / wrong key type
    try:
        generate_key(db, "ML-KEM", "512", "crypto-test-suite", actor_id)
        rec("PQC-T10", "Unsupported algorithm rejected (ML-KEM-512)", "UNSUPPORTED_ALGORITHM", "generated", False)
    except CryptoError as e:
        rec("PQC-T10", "Unsupported algorithm rejected (ML-KEM-512)", "UNSUPPORTED_ALGORITHM", e.code, e.code == "UNSUPPORTED_ALGORITHM")
    try:
        generate_key(db, "RSA-QX", "9000", "crypto-test-suite", actor_id)
        rec("PQC-T10b", "Unregistered algorithm rejected", "UNSUPPORTED_ALGORITHM", "generated", False)
    except CryptoError as e:
        rec("PQC-T10b", "Unregistered algorithm rejected", "UNSUPPORTED_ALGORITHM", e.code, e.code == "UNSUPPORTED_ALGORITHM")
    try:
        sign_bytes(db, None, msg, "no key", actor_id)
        rec("PQC-T11", "Missing key reference blocks operation", "MISSING_KEY_REFERENCE", "signed", False)
    except CryptoError as e:
        rec("PQC-T11", "Missing key reference blocks operation", "MISSING_KEY_REFERENCE", e.code, e.code == "MISSING_KEY_REFERENCE")
    v = verify_bytes(None, msg, "AAAA")
    rec("PQC-T11b", "Verification without registered key blocked", "BLOCKED", v["outcome"], v["outcome"] == "BLOCKED")
    kk = generate_key(db, "ML-KEM", "768", "crypto-test-suite", actor_id, valid_days=1)
    try:
        sign_bytes(db, kk.id, msg, "kem cannot sign", actor_id)
        rec("PQC-T12", "ML-KEM key cannot be used to sign", "WRONG_KEY_TYPE", "signed", False)
    except CryptoError as e:
        rec("PQC-T12", "ML-KEM key cannot be used to sign", "WRONG_KEY_TYPE", e.code, e.code == "WRONG_KEY_TYPE")
    kk.lifecycle_status = "retired"
    # repeated test reproducibility (deterministic hashing; signature verification repeatable)
    k = generate_key(db, "ML-DSA", "65", "crypto-test-suite", actor_id, valid_days=1)
    sr = sign_bytes(db, k.id, msg, "repeat", actor_id)
    outs = {verify_bytes(k, msg, sr.signature_b64)["outcome"] for _ in range(5)}
    rec("PQC-T13", "Repeated verification reproducible (5 runs)", "{VALID}", str(sorted(outs)), outs == {"VALID"})
    k.lifecycle_status = "retired"
    h1, h2 = hashlib.sha384(msg).hexdigest(), hashlib.sha512(msg).hexdigest()
    rec("PQC-T14", "SHA-384 / SHA-512 known-answer (empty string)", "match FIPS 180-4 KAT",
        "match" if hashlib.sha384(b"").hexdigest().startswith("38b060a751ac9638") and hashlib.sha512(b"").hexdigest().startswith("cf83e1357eefb8bd") else "mismatch",
        hashlib.sha384(b"").hexdigest().startswith("38b060a751ac9638"), sha384_len=len(h1) // 2, sha512_len=len(h2) // 2)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    db.flush()
    passed = sum(1 for r in results if r["result"] == "PASS")
    return {"results": results, "passed": passed, "failed": len(results) - passed, "peak_python_memory_kb": peak / 1024,
            "implementation": IMPLEMENTATION, "coverage": sorted({r["test_id"].split("-")[1] for r in results})}


def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()
