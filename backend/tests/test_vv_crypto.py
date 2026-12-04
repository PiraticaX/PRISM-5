import base64
import io
import zipfile

import pytest

from conftest import run_experiment, stop_and_wait


@pytest.mark.vv("VV-016", "VV-017")
def test_crypto_suite_all_pass(users):
    r = users["engineer"].post("/api/crypto/test-suite")
    assert r.status_code == 200
    res = r.json()
    assert res["failed"] == 0 and res["passed"] >= 14, [x for x in res["results"] if x["result"] != "PASS"]
    assert "accreditation" in res["statement"]
    txt = str(res)
    assert "private" not in txt.lower() or "never" in txt.lower()


@pytest.mark.vv("VV-016")
def test_sign_verify_roundtrip(users):
    eng, rev = users["engineer"], users["reviewer"]
    k = eng.post("/api/crypto/keys", json={"algorithm": "ML-DSA", "parameter_set": "65", "usage": "pytest-signing"}).json()
    assert set(k) >= {"id", "public_key_fingerprint", "lifecycle_status"}
    assert not any(x in str(k).lower() for x in ("seed", "private_key", "secret"))
    s = eng.post("/api/crypto/sign", json={"key_id": k["id"], "message": "synthetic artifact"}).json()
    assert s["signature_size"] == 3309
    v = rev.post("/api/crypto/verify", json={"key_id": k["id"], "message": "synthetic artifact", "signature_b64": s["signature_b64"]}).json()
    assert v["outcome"] == "VALID"


@pytest.mark.vv("VV-017")
def test_modified_message_and_revoked_key_rejected(users):
    eng = users["engineer"]
    k = eng.post("/api/crypto/keys", json={"algorithm": "ML-DSA", "parameter_set": "44", "usage": "pytest-signing"}).json()
    s = eng.post("/api/crypto/sign", json={"key_id": k["id"], "message": "abc"}).json()
    assert eng.post("/api/crypto/verify", json={"key_id": k["id"], "message": "abd", "signature_b64": s["signature_b64"]}).json()["outcome"] == "INVALID"
    eng.post(f"/api/crypto/keys/{k['id']}/revoke", json={"reason": "pytest"})
    v = eng.post("/api/crypto/verify", json={"key_id": k["id"], "message": "abc", "signature_b64": s["signature_b64"]}).json()
    assert v["outcome"] == "REJECTED" and v["reason"] == "KEY_REVOKED"
    assert eng.post("/api/crypto/sign", json={"key_id": k["id"], "message": "abc"}).status_code == 422
    assert eng.post("/api/crypto/keys", json={"algorithm": "ML-KEM", "parameter_set": "512", "usage": "x"}).status_code == 422


def test_kem_and_hybrid(users):
    eng = users["engineer"]
    k = eng.post("/api/crypto/keys", json={"algorithm": "ML-KEM", "parameter_set": "768", "usage": "pytest-kem"}).json()
    r = eng.post("/api/crypto/kem/roundtrip", json={"key_id": k["id"]}).json()
    assert r["shared_secret_match"] is True and "shared_secret" not in {kk for kk in r if kk != "shared_secret_match" and kk != "shared_secret_size"}
    ok = eng.post("/api/crypto/hybrid/roundtrip", json={"key_id": k["id"], "plaintext": "hello lab"}).json()
    assert ok["outcome"] == "DECRYPTED" and ok["matches_input"]
    for t in ("ciphertext", "nonce", "aad", "kem_ciphertext"):
        bad = eng.post("/api/crypto/hybrid/roundtrip", json={"key_id": k["id"], "plaintext": "hello lab", "tamper": t}).json()
        assert bad["outcome"] == "REJECTED" and "plaintext" not in bad


@pytest.mark.vv("VV-017", "VV-023")
def test_evidence_package_manifest_and_tamper_detection(users):
    ctl, rev = users["controller"], users["reviewer"]
    eid = run_experiment(ctl, "SCN-DEMO-01-R1", ticks=40)
    stop_and_wait(ctl, eid)
    rp = rev.post("/api/reports/evidence-packages", json={"experiment_id": eid})
    assert rp.status_code == 200, rp.text
    rp = rp.json()
    z = rev.get(f"/api/reports/{rp['id']}/download").content
    zf = zipfile.ZipFile(io.BytesIO(z))
    names = {n.split("/", 1)[1] for n in zf.namelist()}
    for req in ("MANIFEST.json", "SIGNATURE.json", "experiment.json", "configuration.json", "results.json", "decision_receipts.json",
                "fault_tests.json", "audit_extract.json", "approvals.json", "limitations.json", "report.html", "qiris-mark.png",
                "recording/manifest.json", "recording/manifest.sig.json"):
        assert req in names, req
    prefix = zf.namelist()[0].split("/")[0]
    from app.config import REPO_ROOT
    assert zf.read(f"{prefix}/qiris-mark.png") == (REPO_ROOT / "assets/brand/qiris-mark.png").read_bytes()  # logo unaltered
    sig = __import__("json").loads(zf.read(f"{prefix}/SIGNATURE.json"))
    assert "private" not in " ".join(sig.keys()).lower()
    assert rev.post("/api/reports/verify", files={"file": ("p.zip", z, "application/zip")}).json()["outcome"] == "VALID"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for n in zf.namelist():
            d = zf.read(n)
            if n.endswith("limitations.json"):
                d = d.replace(b"SYNTHETIC", b"REAL-AIR")
            out.writestr(n, d)
    v = rev.post("/api/reports/verify", files={"file": ("p.zip", buf.getvalue(), "application/zip")}).json()
    assert v["outcome"] == "INVALID" and any(c["result"] == "MODIFIED" for c in v["checks"])
    assert rev.post("/api/reports/verify", files={"file": ("x.zip", b"not a zip", "application/zip")}).json()["outcome"] == "REJECTED"
