"""Startup preflight: real initialisation checks shown on the startup screen (FDD startup sequence).

Each check executes the actual subsystem and reports PASS / WARN / FAIL with measured duration.
Nothing here is cosmetic: a FAIL blocks the dependent capability and is reported as such.
"""
from __future__ import annotations

import hashlib
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import text

from .. import APP_VERSION
from ..config import REPO_ROOT, settings

_lock = threading.Lock()
LAST: dict[str, Any] = {"status": "NOT_RUN", "checks": [], "started_at": None, "finished_at": None}
EXPECTED_SCHEMA = "0003_advisory_extensions"


def _check(cid: str, name: str, fn: Callable[[], tuple[str, str, dict[str, Any]]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        status, detail, ev = fn()
    except Exception as exc:  # a crashing check is a FAIL, never hidden
        status, detail, ev = "FAIL", f"{type(exc).__name__}: {exc}", {}
    return {"id": cid, "name": name, "status": status, "detail": detail, "evidence": ev,
            "duration_ms": round((time.perf_counter() - t0) * 1000, 2)}


def c_config():
    issues = []
    if settings.environment == "production" and not settings.keystore_key_b64:
        issues.append("PRISM_KEYSTORE_KEY not set in production environment")
    if "prism_dev_only" in settings.database_url and settings.environment == "production":
        issues.append("development database password in production environment")
    ev = {"environment": settings.environment, "profile": settings.deployment_profile, "version": APP_VERSION, "build_id": settings.build_id,
          "tick_hz": settings.sim_tick_hz}
    return ("FAIL" if issues else "PASS"), ("; ".join(issues) or "Configuration loaded from environment."), ev


def c_database():
    from ..db import engine
    t0 = time.perf_counter()
    with engine.connect() as c:
        ver = c.execute(text("SHOW server_version")).scalar()
    return "PASS", f"PostgreSQL {ver} reachable.", {"latency_ms": round((time.perf_counter() - t0) * 1000, 2), "server_version": ver}


def c_schema():
    from ..db import engine
    with engine.connect() as c:
        try:
            rev = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
        except Exception:
            c.rollback()
            rev = None
        trig = c.execute(text("SELECT count(*) FROM pg_trigger WHERE tgname = 'audit_events_immutable'")).scalar()
    if rev is None:
        return "FAIL", "Database schema not migrated (alembic_version missing). Run: alembic upgrade head.", {}
    st = "PASS" if rev == EXPECTED_SCHEMA and trig else "FAIL"
    return st, f"Schema revision {rev}; audit immutability trigger {'present' if trig else 'MISSING'}.", {"revision": rev, "expected": EXPECTED_SCHEMA}


def c_audit():
    from .. import audit
    from ..db import session_scope
    with session_scope() as db:
        r = audit.verify_chain(db)
    return ("PASS" if r.get("intact") else "FAIL"), (f"Audit hash chain verified over {r.get('checked')} events." if r.get("intact")
                                                   else f"Audit chain broken at seq {r.get('broken_at')}."), r


def c_storage():
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=settings.storage_dir, delete=True) as fh:
        fh.write(b"prism-preflight")
        fh.flush()
    free = shutil.disk_usage(settings.storage_dir).free / 1e6
    st = "PASS" if free >= settings.min_free_disk_mb else "WARN"
    return st, f"Storage writable; {free:,.0f} MB free (minimum {settings.min_free_disk_mb} MB for recording).", {"free_mb": free}


def c_keystore():
    from ..db import session_scope
    from . import crypto
    ks = crypto.keystore()
    with session_scope() as db:
        k = crypto.ensure_lab_signing_key(db)
        kid, fp = k.id, k.public_key_fingerprint[:24]
    mode = "PERSISTENT" if settings.keystore_key_b64 else "EPHEMERAL"
    st = "PASS" if mode == "PERSISTENT" else "WARN"
    return st, (f"Keystore {mode}; laboratory signing key {kid} available." +
                ("" if mode == "PERSISTENT" else " PRISM_KEYSTORE_KEY not set: private keys are lost on restart.")), \
        {"mode": mode, "signing_key": kid, "fingerprint_prefix": fp, "sealed": ks is not None}


def c_pqc():
    from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem
    sk = mldsa.MLDSA65PrivateKey.generate()
    msg = b"PRISM-LAB preflight"
    sig = sk.sign(msg)
    sk.public_key().verify(sig, msg)
    tampered_ok = True
    try:
        sk.public_key().verify(sig, msg + b"x")
        tampered_ok = False
    except Exception:
        pass
    dk = mlkem.MLKEM768PrivateKey.generate()
    k1, ct = dk.public_key().encapsulate()
    match = dk.decapsulate(ct) == k1
    ok = tampered_ok and match
    return ("PASS" if ok else "FAIL"), ("ML-DSA-65 sign/verify, tamper rejection and ML-KEM-768 encapsulation self-test passed."
                                        if ok else "PQC self-test failed."), {"signature_bytes": len(sig), "kem_match": match}


def c_simulation():
    from ..simulation.runtime import ExperimentRuntime, RuntimeSink
    from ..simulation.scenario_defaults import default_config, validate_config

    class _Null(RuntimeSink):
        def next_receipt_id(self):
            return "DR-SELFTEST"

    cfg = default_config()
    v = validate_config(cfg)
    rt = ExperimentRuntime("EXP-PREFLIGHT0", cfg, 1, _Null(), None)
    rt.state = "PAUSED"
    t0 = time.perf_counter()
    rt.step(20)
    ms = (time.perf_counter() - t0) * 1000 / 20
    f = rt.last_frame
    ok = v["valid"] and f is not None and f["sim_time_s"] > 1.9
    return ("PASS" if ok else "FAIL"), f"GRAM-1 model and validation pipeline executed 20 ticks ({ms:.2f} ms/tick).", \
        {"ms_per_tick": round(ms, 3), "default_scenario_valid": v["valid"], "sources": len(f["sources"]) if f else 0}


def c_models():
    from ..db import session_scope
    from .models_registry import active_model_versions, load_active_health_model
    with session_scope() as db:
        m = load_active_health_model(db)
        mv = active_model_versions(db)
    if m is None:
        return "PASS", "Advisory rules + independent checker loaded. No ML health model active (rules only).", mv
    return "PASS", f"Active approved health model loaded and hash-verified: {mv}.", mv


def c_assets():
    brand = REPO_ROOT / "assets" / "brand"
    sums = brand / "SHA256SUMS"
    bad = []
    for line in sums.read_text().splitlines():
        h, name = line.split()
        if hashlib.sha256((brand / name).read_bytes()).hexdigest() != h:
            bad.append(name)
    front = (settings.frontend_dist / "index.html").exists()
    st = "FAIL" if bad else ("PASS" if front else "WARN")
    return st, (f"Brand assets {'MODIFIED: ' + ', '.join(bad) if bad else 'match recorded SHA-256'}; "
                f"frontend bundle {'present' if front else 'NOT BUILT (API-only mode)'}."), {"frontend_dist": str(settings.frontend_dist)}


def c_compute():
    from .observability import gpu_info, host_snapshot
    h = host_snapshot()
    g = gpu_info()
    return "PASS", f"{h['cpu_count']} CPU cores, {h['memory_total_mb']:,.0f} MB RAM; GPU {g['status']}.", {"gpu": g, "cpu_count": h["cpu_count"]}


CHECKS = [("PF-01", "Configuration", c_config), ("PF-02", "Database connectivity", c_database), ("PF-03", "Schema revision", c_schema),
          ("PF-04", "Audit chain integrity", c_audit), ("PF-05", "Storage", c_storage), ("PF-06", "Keystore and signing key", c_keystore),
          ("PF-07", "Post-quantum cryptography self-test", c_pqc), ("PF-08", "Simulation engine self-test", c_simulation),
          ("PF-09", "Advisory engine and model registry", c_models), ("PF-10", "Assets and frontend bundle", c_assets),
          ("PF-11", "Compute resources", c_compute)]
DEPENDS = {"PF-04": "PF-03", "PF-06": "PF-03", "PF-09": "PF-03"}


def run_all() -> dict[str, Any]:
    with _lock:
        LAST.update({"status": "RUNNING", "checks": [], "started_at": time.time(), "finished_at": None})
        res = {}
        for cid, name, fn in CHECKS:
            dep = DEPENDS.get(cid)
            if cid in ("PF-03",) and res.get("PF-02", {}).get("status") == "FAIL" or dep and res.get(dep, {}).get("status") == "FAIL":
                r = {"id": cid, "name": name, "status": "BLOCKED", "detail": "Blocked by failed prerequisite check.", "evidence": {}, "duration_ms": 0}
            else:
                r = _check(cid, name, fn)
            res[cid] = r
            LAST["checks"].append(r)
        sts = [r["status"] for r in res.values()]
        LAST["status"] = "FAIL" if ("FAIL" in sts or "BLOCKED" in sts) else ("WARN" if "WARN" in sts else "PASS")
        LAST["finished_at"] = time.time()
        return dict(LAST)
