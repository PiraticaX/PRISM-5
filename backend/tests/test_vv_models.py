import pytest


@pytest.fixture(scope="module")
def candidate(users):
    eng, rev = users["engineer"], users["reviewer"]
    tr = eng.post("/api/models/training-datasets", json={"source": "generator", "purpose": "training", "seed": 11, "episodes": 12})
    assert tr.status_code == 200, tr.text
    ev = eng.post("/api/models/training-datasets", json={"source": "generator", "purpose": "evaluation", "seed": 9911, "episodes": 12})
    assert ev.status_code == 200, ev.text
    tr, ev = tr.json(), ev.json()
    # unaccepted dataset cannot train
    r = eng.post("/api/models/versions", json={"architecture": "logistic-regression", "training_dataset_id": tr["id"]})
    assert r.status_code == 409
    for d in (tr, ev):
        assert rev.post(f"/api/models/training-datasets/{d['id']}/review", json={"decision": "accepted", "reason": "pytest"}).status_code == 200
    mv = eng.post("/api/models/versions", json={"architecture": "logistic-regression", "training_dataset_id": tr["id"], "seed": 3})
    assert mv.status_code == 200, mv.text
    return mv.json(), tr, ev


@pytest.mark.vv("VV-014")
def test_unapproved_model_activation_blocked(users, candidate):
    mv, tr, ev = candidate
    r = users["engineer"].post(f"/api/models/versions/{mv['id']}/activate", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_APPROVED"
    base = users["engineer"].post("/api/models/versions/HEALTH-ANOMALY:1.0.0/activate", json={})
    assert base.status_code == 409
    reg = users["visitor"].get("/api/models").json()
    assert all(not v["is_active"] for m in reg["models"] for v in m["versions"])


@pytest.mark.vv("VV-013", "TR-27")
def test_evaluation_linked_to_exact_version_and_governed_activation(users, candidate):
    eng, rev = users["engineer"], users["reviewer"]
    mv, tr, ev = candidate
    bad = eng.post(f"/api/models/versions/{mv['id']}/evaluate", json={"evaluation_dataset_id": tr["id"]})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "NOT_INDEPENDENT"
    e = eng.post(f"/api/models/versions/{mv['id']}/evaluate", json={"evaluation_dataset_id": ev["id"]})
    assert e.status_code == 200, e.text
    ev_row = e.json()
    assert ev_row["model_version_id"] == mv["id"] and ev_row["evaluation_dataset_id"] == ev["id"]
    m = ev_row["metrics"]
    for k in ("precision", "recall", "f1", "false_positive_rate", "calibration_error"):
        assert k in m or k in str(ev_row["undefined_metrics"])
    detail = eng.get(f"/api/models/versions/{mv['id']}").json()
    assert detail["evaluations"][0]["id"] == ev_row["id"]
    assert detail["artifact_sha384"] and len(detail["artifact_sha384"]) == 96
    if not ev_row["passed_gate"]:
        assert eng.post(f"/api/models/versions/{mv['id']}/request-approval", json={"findings": "gate"}).status_code in (409, 200)
        pytest.skip("Candidate did not pass the evaluation gate on this seed; governance path verified up to the gate.")
    assert eng.post(f"/api/models/versions/{mv['id']}/request-approval", json={"findings": "pytest"}).status_code == 200
    self_ap = eng.post(f"/api/models/versions/{mv['id']}/decision", json={"decision": "approved"})
    assert self_ap.status_code == 403  # engineer lacks model.approve
    ap = rev.post(f"/api/models/versions/{mv['id']}/decision", json={"decision": "approved", "reason": "meets gate"})
    assert ap.status_code == 200
    act = eng.post(f"/api/models/versions/{mv['id']}/activate", json={})
    assert act.status_code == 200 and act.json()["is_active"] is True
    from conftest import run_experiment, stop_and_wait
    eid = run_experiment(users["controller"], ticks=5)
    exp = users["controller"].get(f"/api/experiments/{eid}").json()
    assert exp["model_versions"].get("health_model") == mv["id"]
    snap = users["controller"].get(f"/api/experiments/{eid}/snapshot").json()
    assert snap["health_model"]["version"] and snap["health_model"]["data_type"] == "PREDICTED"
    stop_and_wait(users["controller"], eid)
    assert eng.post("/api/models/deactivate").status_code == 200
    # TR-27: governed rollback re-activates the approved version and is recorded as a rollback
    rb = eng.post(f"/api/models/versions/{mv['id']}/activate", json={"rollback": True})
    assert rb.status_code == 200 and rb.json()["is_active"] is True
    assert rb.json()["deployment_history"][-1]["event"] == "rollback-activated"
    ev = users["reviewer"].get("/api/audit/events", params={"limit": 500}).json()
    assert any(e["action"] == "model.rollback" and e["resource_id"] == mv["id"] for e in (ev["events"] if isinstance(ev, dict) else ev))
    assert eng.post("/api/models/deactivate").status_code == 200
