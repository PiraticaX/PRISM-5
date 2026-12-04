"""PRISM-SHIELD: post-quantum cryptographic laboratory (ML-KEM FIPS 203, ML-DSA FIPS 204). No secrets ever leave the server."""
from __future__ import annotations

import base64
import platform

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import CryptographicKey, CryptoTestRun, SignatureRecord, utcnow
from ..services import crypto
from ..services import experiments as svc
from ._common import row

router = APIRouter(prefix="/api/crypto", tags=["crypto"])


def _guard() -> None:
    for rt in list(svc.RUNTIMES.values()):
        if rt.service_interrupted("crypto"):
            raise ApiError(503, "SERVICE_UNAVAILABLE", "Cryptographic service unavailable (laboratory service-interruption test active).")


def _err(exc: crypto.CryptoError):
    return ApiError(422 if exc.code not in ("MISSING_KEY_REFERENCE",) else 404, exc.code, exc.message)


@router.get("/info")
def info(p: Principal = Depends(require("crypto.view"))):
    return {"implementation": crypto.IMPLEMENTATION, "algorithms": crypto.ALGORITHMS, "unsupported": [{"algorithm": a, "parameter_set": ps, "reason": r} for (a, ps), r in crypto.UNSUPPORTED.items()],
            "keystore_mode": "PERSISTENT" if crypto.settings.keystore_key_b64 else "EPHEMERAL",
            "kms": "Not used. AWS KMS post-quantum operation support was not verified and is not relied upon.",
            "statement": "Laboratory demonstration of FIPS 203 / FIPS 204 algorithms. Not FIPS 140 validated; not accreditation.",
            "platform": platform.platform()}


@router.get("/keys")
def keys(p: Principal = Depends(require("crypto.view")), db: Session = Depends(get_db)):
    return [crypto.key_public_dict(k) for k in db.execute(select(CryptographicKey).order_by(CryptographicKey.created_at.desc())).scalars()]


class KeyIn(BaseModel):
    algorithm: str
    parameter_set: str
    usage: str = Field(min_length=3, max_length=64)
    valid_days: int = Field(default=365, ge=1, le=3650)


@router.post("/keys")
def gen_key(body: KeyIn, p: Principal = Depends(require("crypto.manage")), db: Session = Depends(get_db)):
    _guard()
    try:
        k = crypto.generate_key(db, body.algorithm, body.parameter_set, body.usage, p.id, body.valid_days)
    except crypto.CryptoError as exc:
        audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.key_generate", resource_type="key", outcome="failure",
                     reason_code=exc.code, correlation_id=p.correlation_id, detail=body.model_dump())
        raise _err(exc)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.key_generated", resource_type="key", resource_id=k.id,
                 correlation_id=p.correlation_id, detail={"algorithm": k.algorithm, "parameter_set": k.parameter_set, "usage": k.usage},
                 commit=False)
    db.commit()
    return crypto.key_public_dict(k)


class RevokeIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/keys/{kid}/revoke")
def revoke(kid: str, body: RevokeIn, p: Principal = Depends(require("crypto.manage")), db: Session = Depends(get_db)):
    k = db.get(CryptographicKey, kid)
    if k is None:
        raise ApiError(404, "NOT_FOUND", "Key not found")
    k.lifecycle_status = "revoked"
    k.history = list(k.history) + [{"at": utcnow().isoformat(), "event": "revoked", "by": p.id, "reason": body.reason}]
    audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.key_revoked", resource_type="key", resource_id=kid,
                 correlation_id=p.correlation_id, detail={"reason": body.reason}, commit=False)
    db.commit()
    return crypto.key_public_dict(k)


class SignIn(BaseModel):
    key_id: str | None = None
    message: str = Field(min_length=1, max_length=100000)


@router.post("/sign")
def sign(body: SignIn, p: Principal = Depends(require("crypto.manage")), db: Session = Depends(get_db)):
    _guard()
    try:
        s = crypto.sign_bytes(db, body.key_id, body.message.encode(), "user-supplied laboratory message", p.id)
    except crypto.CryptoError as exc:
        audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.sign", resource_type="key", resource_id=body.key_id,
                     outcome="failure", reason_code=exc.code, correlation_id=p.correlation_id)
        raise _err(exc)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.signed", resource_type="signature", resource_id=s.id,
                 correlation_id=p.correlation_id, detail={"key_id": s.key_id, "message_sha384": s.message_sha384}, commit=False)
    db.commit()
    return row(s)


class VerifyIn(BaseModel):
    key_id: str | None = None
    message: str = Field(max_length=100000)
    signature_b64: str = Field(max_length=20000)


@router.post("/verify")
def verify(body: VerifyIn, p: Principal = Depends(require("crypto.verify", "crypto.view", any_of=True)), db: Session = Depends(get_db)):
    _guard()
    k = db.get(CryptographicKey, body.key_id) if body.key_id else None
    v = crypto.verify_bytes(k, body.message.encode(), body.signature_b64)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.verify", resource_type="key", resource_id=body.key_id,
                 outcome="success" if v["outcome"] == "VALID" else "failure", reason_code=v.get("reason"), correlation_id=p.correlation_id,
                 detail={"outcome": v["outcome"]})
    return v


@router.get("/signatures")
def signatures(p: Principal = Depends(require("crypto.view")), db: Session = Depends(get_db)):
    return [row(s) for s in db.execute(select(SignatureRecord).order_by(SignatureRecord.created_at.desc()).limit(200)).scalars()]


@router.post("/signatures/{sid}/verify")
def verify_record(sid: str, p: Principal = Depends(require("crypto.verify")), db: Session = Depends(get_db)):
    """Re-verify a stored signature against the stored message hash's artifact is not possible without the message;
    this verifies the signature record's key status and signature format and reports what can be established."""
    s = db.get(SignatureRecord, sid)
    if s is None:
        raise ApiError(404, "NOT_FOUND", "Signature not found")
    k = db.get(CryptographicKey, s.key_id)
    return {"signature_id": sid, "key_status": crypto.effective_status(k) if k else "MISSING", "algorithm": s.algorithm,
            "parameter_set": s.parameter_set, "message_sha384": s.message_sha384, "signature_size": s.signature_size,
            "note": "Full verification requires the signed artifact; use Reports > Verify package or the verify endpoint."}


class KemIn(BaseModel):
    key_id: str


@router.post("/kem/roundtrip")
def kem(body: KemIn, p: Principal = Depends(require("crypto.test", "crypto.manage", any_of=True)), db: Session = Depends(get_db)):
    _guard()
    k = db.get(CryptographicKey, body.key_id)
    if k is None:
        raise ApiError(404, "MISSING_KEY_REFERENCE", "Key not registered")
    try:
        r = crypto.kem_roundtrip(k)
    except crypto.CryptoError as exc:
        raise _err(exc)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.kem_roundtrip", resource_type="key", resource_id=k.id,
                 correlation_id=p.correlation_id, detail={"match": r["shared_secret_match"]})
    return r


class HybridIn(BaseModel):
    key_id: str
    plaintext: str = Field(max_length=10000)
    aad: str = Field(default="PRISM-LAB", max_length=200)
    tamper: str | None = Field(default=None, pattern="^(ciphertext|nonce|aad|kem_ciphertext)$")


@router.post("/hybrid/roundtrip")
def hybrid(body: HybridIn, p: Principal = Depends(require("crypto.test", "crypto.manage", any_of=True)), db: Session = Depends(get_db)):
    """Encrypt with ML-KEM + HKDF-SHA384 + AES-256-GCM, optionally tamper, then decrypt. Plaintext is returned only on success."""
    _guard()
    k = db.get(CryptographicKey, body.key_id)
    if k is None or k.algorithm != "ML-KEM":
        raise ApiError(422, "WRONG_KEY_TYPE", "An ML-KEM key is required.")
    env = crypto.hybrid_encrypt(k, body.plaintext.encode(), body.aad.encode())
    if body.tamper:
        f = {"ciphertext": "ciphertext_b64", "nonce": "nonce_b64", "aad": "aad_b64", "kem_ciphertext": "kem_ciphertext_b64"}[body.tamper]
        raw = bytearray(base64.b64decode(env[f]) or b"\0")
        raw[0] ^= 0x01
        env[f] = base64.b64encode(bytes(raw)).decode()
    try:
        pt = crypto.hybrid_decrypt(k, env)
        res = {"outcome": "DECRYPTED", "plaintext": pt.decode(errors="replace"), "matches_input": pt == body.plaintext.encode()}
    except crypto.CryptoError as exc:
        res = {"outcome": "REJECTED", "reason": exc.code, "detail": exc.message}
    audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.hybrid_roundtrip", resource_type="key", resource_id=k.id,
                 correlation_id=p.correlation_id, detail={"tamper": body.tamper, "outcome": res["outcome"]})
    return {"envelope": {k2: (v[:64] + "...") if isinstance(v, str) and len(v) > 64 else v for k2, v in env.items()}, **res}


@router.post("/test-suite")
def test_suite(p: Principal = Depends(require("crypto.test")), db: Session = Depends(get_db)):
    _guard()
    r = crypto.run_test_suite(db, p.id)
    tr = CryptoTestRun(executed_by=p.id, implementation=r["implementation"], results=r["results"], passed=r["passed"], failed=r["failed"],
                       environment={"platform": platform.platform(), "python": platform.python_version(),
                                    "peak_python_memory_kb": r["peak_python_memory_kb"]})
    db.add(tr)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="crypto.test_suite", resource_type="crypto_test_run", resource_id=tr.id,
                 outcome="success" if r["failed"] == 0 else "failure", correlation_id=p.correlation_id,
                 detail={"passed": r["passed"], "failed": r["failed"]}, commit=False)
    db.commit()
    return {"run_id": tr.id, **r, "statement": "Results demonstrate laboratory behaviour only; they do not constitute accreditation."}


@router.get("/test-runs")
def test_runs(p: Principal = Depends(require("crypto.view")), db: Session = Depends(get_db)):
    return [row(t) for t in db.execute(select(CryptoTestRun).order_by(CryptoTestRun.executed_at.desc()).limit(50)).scalars()]
