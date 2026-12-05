import pytest
from sqlalchemy import create_engine, text

from conftest import TEST_DB


@pytest.mark.vv("VV-018")
def test_audit_chain_intact_and_events_preserved(users):
    rev = users["reviewer"]
    v = rev.get("/api/audit/verify").json()
    assert v["intact"] is True and v["checked"] > 10
    for a in ("auth.login", "experiment.created", "experiment.start", "authorization.denied", "receipt.generated"):
        ev = rev.get("/api/audit/events", params={"action": a, "limit": 50}).json()["events"]
        assert ev and all(e["action"].startswith(a) for e in ev), a
    assert all(e["record_hash"] and e["prev_hash"] for e in ev)


@pytest.mark.vv("VV-018")
def test_audit_append_only_enforced_by_database(users):
    eng = create_engine(TEST_DB)
    with eng.connect() as c:
        for stmt in ("UPDATE audit_events SET outcome='x' WHERE seq=1", "DELETE FROM audit_events WHERE seq=1", "TRUNCATE audit_events"):
            with pytest.raises(Exception) as ei:
                c.execute(text(stmt))
            assert "append-only" in str(ei.value)
            c.rollback()
    eng.dispose()


@pytest.mark.vv("VV-018")
def test_audit_scrubs_secrets(users):
    from app import audit
    from app.db import session_scope
    with session_scope() as db:
        ev = audit.record(db, actor_id="system", actor_role="system", action="test.scrub", resource_type="test",
                          detail={"password": "hunter2-secret", "token": "abc", "nested": {"private_key": "x"}, "ok": 1})
        d = ev.detail
    s = str(d)
    assert "hunter2-secret" not in s and "abc" not in s.replace("abcd", "") and d["ok"] == 1


@pytest.mark.vv("VV-018")
def test_own_audit_scope(users):
    r = users["pilot"].get("/api/audit/events").json()
    assert r["scope"] == "own" and all(e["actor_id"] == users["pilot"].get("/api/auth/me").json()["id"] for e in r["events"])
    assert users["reviewer"].get("/api/audit/export", params={"fmt": "csv"}).status_code == 200


@pytest.mark.vv("VV-024")
def test_version_identifiable(client, users):
    from app import APP_VERSION
    from app.services.startup import EXPECTED_SCHEMA
    assert APP_VERSION == "1.1.0" and EXPECTED_SCHEMA == "0003_advisory_extensions"
    v = client.get("/api/system/version").json()
    assert v["version"] == APP_VERSION and v["build_id"] and v["classification"].startswith("LAB-SYNTHETIC")
    deps = users["visitor"].get("/api/system/deployments").json()
    assert deps and deps[0]["application_version"] == APP_VERSION and deps[0]["schema_revision"] == EXPECTED_SCHEMA
    exps = users["controller"].get("/api/experiments").json()
    assert all(e["application_version"] == APP_VERSION and e["build_id"] == v["build_id"] for e in exps)


@pytest.mark.vv("VV-024")
def test_startup_preflight_real_checks(client, users):
    s = client.get("/api/system/startup").json()
    ids = [c["id"] for c in s["checks"]]
    assert ids == [f"PF-{i:02d}" for i in range(1, 12)]
    st = {c["id"]: c["status"] for c in s["checks"]}
    for k in ("PF-02", "PF-03", "PF-04", "PF-07", "PF-08"):
        assert st[k] == "PASS", (k, s)
    assert "evidence" not in s["checks"][0]  # public endpoint shows no evidence detail
    m = users["visitor"].get("/api/system/metrics").text
    assert "prism_http_requests_total" in m
    st2 = users["visitor"].get("/api/system/status").json()
    assert st2["host"]["data_type"] == "MEASURED" and st2["host"]["gpu"]["status"] in ("AVAILABLE", "UNAVAILABLE")


@pytest.mark.vv("VV-018")
def test_audit_chain_verifies_whatever_the_database_session_time_zone(users):
    """Regression: PostgreSQL returns timestamptz in the session time zone (Homebrew defaults to the local zone),
    which must not break the hash chain."""
    from sqlalchemy.orm import Session as _S
    from app import audit
    eng = create_engine(TEST_DB)
    with _S(eng) as db:
        db.execute(text("SET TIME ZONE 'Asia/Kolkata'"))
        audit.record(db, actor_id="system", actor_role="system", action="test.timezone", resource_type="test")
        assert audit.verify_chain(db)["intact"] is True
        db.execute(text("SET TIME ZONE 'America/Los_Angeles'"))
        assert audit.verify_chain(db)["intact"] is True
    eng.dispose()
