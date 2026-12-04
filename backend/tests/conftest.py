"""Test harness: real PostgreSQL test database (prism_test), real storage in a temporary directory, real app."""
from __future__ import annotations

import os
import secrets
import shutil
import tempfile
from pathlib import Path

import pytest

TEST_DB = os.getenv("PRISM_TEST_DATABASE_URL", "postgresql+psycopg://prism:prism_dev_only@localhost:5432/prism_test")
_STORAGE = Path(tempfile.mkdtemp(prefix="prism-test-storage-"))
os.environ["PRISM_DATABASE_URL"] = TEST_DB
os.environ["PRISM_STORAGE_DIR"] = str(_STORAGE)
os.environ["PRISM_ENVIRONMENT"] = "test"
os.environ.setdefault("PRISM_KEYSTORE_KEY", __import__("base64").b64encode(os.urandom(32)).decode())  # test-only, per-run random

from sqlalchemy import create_engine, text  # noqa: E402


def _reset_schema() -> None:
    eng = create_engine(TEST_DB)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    eng.dispose()
    from alembic import command
    from alembic.config import Config
    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")


_reset_schema()

from fastapi.testclient import TestClient  # noqa: E402

from app.db import session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User, WorkspaceMember  # noqa: E402
from app.security import hash_password, login_ip_limiter  # noqa: E402
from app.seed import seed  # noqa: E402

ROLE_WS = {"pilot": ["WS-DEMO", "WS-TEST"], "controller": ["WS-DEMO", "WS-TEST"], "engineer": ["WS-DEMO", "WS-TEST", "WS-RESEARCH"],
           "reviewer": ["WS-DEMO", "WS-TEST", "WS-RESEARCH"], "admin": ["WS-DEMO", "WS-TEST", "WS-RESEARCH"], "visitor": ["WS-DEMO"]}
PASSWORDS: dict[str, str] = {}


@pytest.fixture(scope="session")
def client():
    with session_scope() as db:
        seed(db)
        for role, wss in ROLE_WS.items():
            pw = "Tst-" + secrets.token_urlsafe(14)
            PASSWORDS[f"t.{role}"] = pw
            u = User(username=f"t.{role}", display_name=f"Test {role}", role_name=role, password_hash=hash_password(pw),
                     must_change_password=False, created_by="pytest")
            db.add(u)
            db.flush()
            for w in wss:
                db.add(WorkspaceMember(workspace_id=w, user_id=u.id))
    with TestClient(app) as c:
        import time
        from app.services import startup
        for _ in range(100):
            if startup.LAST["status"] not in ("NOT_RUN", "RUNNING"):
                break
            time.sleep(0.1)
        yield c
    shutil.rmtree(_STORAGE, ignore_errors=True)


def login(client, username: str, password: str | None = None):
    login_ip_limiter.reset()
    return client.post("/api/auth/login", json={"username": username, "password": password or PASSWORDS[username]})


class As:
    """Authenticated request helper for one role."""

    def __init__(self, client, role: str):
        r = login(client, f"t.{role}")
        assert r.status_code == 200, r.text
        self.c = client
        self.token = r.json()["token"]
        self.h = {"Authorization": f"Bearer {self.token}"}
        self.role = role

    def get(self, url, **kw):
        return self.c.get(url, headers=self.h, **kw)

    def post(self, url, **kw):
        return self.c.post(url, headers={**self.h, **kw.pop("headers", {})}, **kw)

    def patch(self, url, **kw):
        return self.c.patch(url, headers=self.h, **kw)


@pytest.fixture(scope="session")
def users(client):
    return {r: As(client, r) for r in ROLE_WS}


def run_experiment(u: As, version="SCN-TEST-01-R1", ticks=0, title="pytest"):
    """Create -> validate -> initialise -> start -> pause; then step deterministically."""
    e = u.post("/api/experiments", json={"scenario_version_id": version, "title": title})
    assert e.status_code == 200, e.text
    eid = e.json()["id"]
    for cmd in ("validate", "initialise", "start", "pause"):
        r = u.post(f"/api/experiments/{eid}/commands/{cmd}")
        assert r.status_code == 200, (cmd, r.text)
    if ticks:
        step(u, eid, ticks)
    return eid


def step(u: As, eid: str, ticks: int):
    while ticks > 0:
        n = min(ticks, 600)
        r = u.post(f"/api/experiments/{eid}/commands/step", json={"ticks": n})
        assert r.status_code == 200, r.text
        ticks -= n


def stop_and_wait(u: As, eid: str, timeout: float = 30):
    import time
    r = u.post(f"/api/experiments/{eid}/commands/stop")
    assert r.status_code == 200, r.text
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = u.get(f"/api/experiments/{eid}").json()["status"]
        if st in ("COMPLETED", "FAILED"):
            return st
        time.sleep(0.2)
    raise AssertionError("experiment did not finalise")


# ---------------------------------------------------------------- VV traceability output (reports/vv_results.json)
_VV: dict[str, list[dict]] = {}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    out = yield
    rep = out.get_result()
    m = item.get_closest_marker("vv")
    if m is None:
        return
    if rep.when == "call" or (rep.when == "setup" and rep.outcome != "passed"):
        status = {"passed": "PASS", "failed": "FAIL", "skipped": "NOT RUN"}[rep.outcome]
        reason = None
        if rep.outcome == "skipped":
            reason = str(rep.longrepr[-1]) if isinstance(rep.longrepr, tuple) else str(rep.longrepr)
        elif rep.outcome == "failed":
            reason = str(rep.longrepr)[-600:]
        for vid in m.args:
            _VV.setdefault(vid, []).append({"test": item.nodeid, "status": status, "reason": reason,
                                            "duration_s": round(rep.duration, 3)})


def pytest_sessionfinish(session, exitstatus):
    import datetime
    import json
    if not _VV:
        return
    out = Path(__file__).resolve().parents[2] / "reports"
    out.mkdir(exist_ok=True)
    summary = {}
    for vid in sorted(_VV):
        sts = {t["status"] for t in _VV[vid]}
        summary[vid] = {"status": "FAIL" if "FAIL" in sts else ("NOT RUN" if sts == {"NOT RUN"} else "PASS"), "tests": _VV[vid]}
    prev = {}
    p = out / "vv_results.json"
    if p.exists():
        try:
            prev = json.loads(p.read_text()).get("cases", {})
        except Exception:
            prev = {}
    prev.update(summary)
    p.write_text(json.dumps({"generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "suite": "backend-pytest",
                             "cases": prev}, indent=2))
