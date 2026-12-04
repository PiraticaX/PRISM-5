import pytest

from conftest import As, login


@pytest.mark.vv("VV-001")
def test_authorised_login_and_me(client, users):
    r = users["engineer"].get("/api/auth/me")
    assert r.status_code == 200
    me = r.json()
    assert me["role"] == "engineer" and "research.run" in me["permissions"]
    assert "password_hash" not in str(me)


@pytest.mark.vv("VV-001")
def test_bad_password_generic_message_and_audited(client, users):
    r = login(client, "t.visitor", "wrong-password-123")
    assert r.status_code == 401 and r.json()["error"]["code"] == "LOGIN_FAILED"
    r2 = login(client, "nobody-here", "x" * 12)
    assert r2.status_code == 401 and r2.json()["error"]["message"] == r.json()["error"]["message"]
    ev = users["reviewer"].get("/api/audit/events", params={"action": "auth.login"}).json()["events"]
    assert any(e["outcome"] == "failure" and e["reason_code"] == "BAD_PASSWORD" for e in ev)
    assert "wrong-password-123" not in str(ev)  # credentials never logged


@pytest.mark.vv("VV-001")
def test_unauthenticated_rejected(client):
    assert client.get("/api/experiments").status_code == 401
    assert client.get("/api/experiments", headers={"Authorization": "Bearer forged"}).status_code == 401


@pytest.mark.vv("VV-001")
def test_lockout_after_repeated_failures(client, users):
    from app.db import session_scope
    from app.models import User
    from app.security import hash_password
    with session_scope() as db:
        db.add(User(username="t.lockme", display_name="L", role_name="visitor", password_hash=hash_password("Correct-horse-9!"),
                    must_change_password=False))
    for _ in range(5):
        login(client, "t.lockme", "Wrong-pass-0000")
    r = login(client, "t.lockme", "Correct-horse-9!")
    assert r.status_code == 423 and r.json()["error"]["code"] == "ACCOUNT_LOCKED"


@pytest.mark.vv("VV-001")
def test_session_lock_unlock(client):
    u = As(client, "visitor")
    assert u.post("/api/auth/lock").status_code == 200
    assert u.get("/api/experiments").status_code == 423
    assert u.post("/api/auth/unlock", json={"password": "nope"}).status_code == 401
    from conftest import PASSWORDS
    assert u.post("/api/auth/unlock", json={"password": PASSWORDS["t.visitor"]}).status_code == 200
    assert u.get("/api/experiments").status_code == 200
    assert u.post("/api/auth/logout").status_code == 200
    assert u.get("/api/auth/me").status_code == 401


@pytest.mark.vv("VV-001")
def test_password_policy_and_admin_created_user(client, users):
    r = users["admin"].post("/api/admin/users", json={"username": "t.newuser", "display_name": "New", "role": "visitor"})
    assert r.status_code == 200
    tmp = r.json()["temporary_password"]
    lr = login(client, "t.newuser", tmp)
    assert lr.status_code == 200 and lr.json()["user"]["must_change_password"] is True
    h = {"Authorization": "Bearer " + lr.json()["token"]}
    weak = client.post("/api/auth/change-password", headers=h, json={"current_password": tmp, "new_password": "short"})
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "PASSWORD_POLICY"
    ok = client.post("/api/auth/change-password", headers=h, json={"current_password": tmp, "new_password": "Much-Longer-Passw0rd"})
    assert ok.status_code == 200
    users_list = users["admin"].get("/api/admin/users").json()
    assert all("password_hash" not in u for u in users_list)


@pytest.mark.vv("VV-001")
def test_admin_reset_code_flow(client, users):
    uid = next(u["id"] for u in users["admin"].get("/api/admin/users").json() if u["username"] == "t.newuser")
    code = users["admin"].post(f"/api/admin/users/{uid}/reset-code").json()["code"]
    bad = client.post("/api/auth/reset/redeem", json={"username": "t.newuser", "code": "AAAAAA-BBBBBB-CCCCCC", "new_password": "Another-Passw0rd-1"})
    assert bad.status_code == 401
    good = client.post("/api/auth/reset/redeem", json={"username": "t.newuser", "code": code, "new_password": "Another-Passw0rd-1"})
    assert good.status_code == 200
    assert login(client, "t.newuser", "Another-Passw0rd-1").status_code == 200
    reqs = users["admin"].get("/api/admin/reset-requests").json()
    assert all("code_hash" not in r for r in reqs)


@pytest.mark.vv("VV-002")
@pytest.mark.parametrize("role,method,url,body", [
    ("pilot", "post", "/api/experiments", {"scenario_version_id": "SCN-TEST-01-R1"}),
    ("visitor", "post", "/api/data/datasets", {"family": "LAB-TEMP", "seed": 1, "duration_s": 5}),
    ("pilot", "get", "/api/audit/verify", None),
    ("engineer", "post", "/api/models/versions/HEALTH-ANOMALY:1.0.0/decision", {"decision": "approved"}),
    ("admin", "post", "/api/models/versions/HEALTH-ANOMALY:1.0.0/decision", {"decision": "approved"}),
    ("controller", "get", "/api/admin/users", None),
    ("reviewer", "post", "/api/crypto/keys", {"algorithm": "ML-DSA", "parameter_set": "65", "usage": "x"}),
    ("visitor", "post", "/api/reports/evidence-packages", {"experiment_id": "EXP-X"}),
])
def test_role_separation(client, users, role, method, url, body):
    u = users[role]
    r = getattr(u, method)(url, **({"json": body} if body is not None else {}))
    assert r.status_code == 403, (role, url, r.status_code, r.text)
    assert r.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.vv("VV-002")
def test_denials_audited(client, users):
    users["pilot"].get("/api/audit/verify")
    ev = users["reviewer"].get("/api/audit/events", params={"action": "authorization.denied"}).json()["events"]
    assert any(e["actor_role"] == "pilot" and e["outcome"] == "denied" for e in ev)
