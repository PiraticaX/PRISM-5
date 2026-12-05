import json

import pytest

from conftest import run_experiment, step, stop_and_wait


def _ws_frame(ws):
    while True:
        m = json.loads(ws.receive_text())
        if m.get("type") == "frame":
            return m


@pytest.mark.vv("VV-006")
def test_dual_console_same_run_identity_and_truth_isolation(client, users):
    ctl, pil = users["controller"], users["pilot"]
    eid = run_experiment(ctl, "SCN-DEMO-01-R1", ticks=5)
    with client.websocket_connect(f"/ws/experiments/{eid}") as wp, client.websocket_connect(f"/ws/experiments/{eid}") as wc:
        wp.send_text(json.dumps({"type": "auth", "token": pil.token}))
        wc.send_text(json.dumps({"type": "auth", "token": ctl.token}))
        hp, hc = json.loads(wp.receive_text()), json.loads(wc.receive_text())
        assert hp["role_filtered"] is True and hc["role_filtered"] is False
        _ws_frame(wp), _ws_frame(wc)  # initial snapshot
        ctl.post(f"/api/experiments/{eid}/conditions", json={"kind": "ENG1_EGT_RISE", "intensity": 0.5})
        step(ctl, eid, 3)
        # frames published while paused may still be queued: read until the stepped frame (condition present) arrives
        fc = _ws_frame(wc)
        for _ in range(60):
            if fc["controller"]["truth"]["conditions"]:
                break
            fc = _ws_frame(wc)
        fp = _ws_frame(wp)
        for _ in range(60):
            if fp["seq"] >= fc["seq"]:
                break
            fp = _ws_frame(wp)
    assert fp["experiment_id"] == fc["experiment_id"] == eid
    assert fp["seq"] == fc["seq"] and fp["sim_time_s"] == fc["sim_time_s"]
    assert "controller" not in fp and "controller" in fc
    assert fc["controller"]["truth"]["conditions"]
    assert "configured" not in fp["environment"]
    assert all(e.get("pilot_visible", True) for e in fp["events"])
    assert "ENG1_EGT_RISE" not in json.dumps(fp)  # hidden fault label never reaches the pilot
    snap = pil.get(f"/api/experiments/{eid}/snapshot").json()
    assert "controller" not in snap
    stop_and_wait(ctl, eid)


@pytest.mark.vv("VV-006")
def test_ws_rejects_missing_or_bad_auth(client, users):
    eid = users["controller"].get("/api/experiments").json()[0]["id"]
    with client.websocket_connect(f"/ws/experiments/{eid}") as w:
        w.send_text(json.dumps({"type": "auth", "token": "bogus"}))
        assert json.loads(w.receive_text())["code"] == "UNAUTHORISED"


@pytest.mark.vv("VV-007")
def test_lifecycle_transitions(client, users):
    u = users["controller"]
    e = u.post("/api/experiments", json={"scenario_version_id": "SCN-TEST-01-R1"}).json()
    eid = e["id"]
    assert u.post(f"/api/experiments/{eid}/commands/start").status_code == 409  # CREATED -> start illegal
    assert u.post(f"/api/experiments/{eid}/commands/validate").status_code == 200
    assert u.post(f"/api/experiments/{eid}/commands/initialise").status_code == 200
    assert u.post(f"/api/experiments/{eid}/commands/step").status_code == 409  # step only when PAUSED
    assert u.post(f"/api/experiments/{eid}/commands/start").status_code == 200
    assert u.post(f"/api/experiments/{eid}/commands/resume").status_code == 409
    assert u.post(f"/api/experiments/{eid}/commands/pause").status_code == 200
    t0 = u.get(f"/api/experiments/{eid}/snapshot").json()["sim_time_s"]
    import time
    time.sleep(0.5)
    assert u.get(f"/api/experiments/{eid}/snapshot").json()["sim_time_s"] == t0  # paused: time frozen
    step(u, eid, 7)
    assert abs(u.get(f"/api/experiments/{eid}/snapshot").json()["sim_time_s"] - (t0 + 0.7)) < 1e-6
    assert u.post(f"/api/experiments/{eid}/commands/resume").status_code == 200
    assert u.post(f"/api/experiments/{eid}/commands/pause").status_code == 200
    r = u.post(f"/api/experiments/{eid}/commands/reset")
    assert r.status_code == 200
    new = r.json()["experiment"]
    assert new["id"] != eid and new["status"] == "INITIALISED" and new["parent_experiment_id"] == eid
    assert u.get(f"/api/experiments/{eid}").json()["status"] in ("COMPLETED", "STOPPING")
    assert u.post(f"/api/experiments/{new['id']}/commands/archive").status_code == 403  # controller lacks experiment.archive
    assert users["engineer"].post(f"/api/experiments/{new['id']}/commands/archive").status_code == 409  # INITIALISED: illegal
    u.post(f"/api/experiments/{new['id']}/commands/stop")


@pytest.mark.vv("VV-007")
def test_idempotency_key(client, users):
    u = users["controller"]
    h = {"Idempotency-Key": "pytest-idem-1"}
    a = u.post("/api/experiments", json={"scenario_version_id": "SCN-TEST-01-R1"}, headers=h).json()
    b = u.post("/api/experiments", json={"scenario_version_id": "SCN-TEST-01-R1"}, headers=h).json()
    assert a["id"] == b["id"]


@pytest.mark.vv("VV-008", "VV-019")
def test_recording_evidence_and_replay(client, users):
    u, pil = users["controller"], users["pilot"]
    eid = run_experiment(u, "SCN-DEMO-01-R1", ticks=50)
    u.post(f"/api/experiments/{eid}/bookmarks", json={"label": "pytest mark"})
    step(u, eid, 30)
    assert stop_and_wait(u, eid) == "COMPLETED"
    e = u.get(f"/api/experiments/{eid}").json()
    rec = e["results"]["recording_manifest"]
    assert rec["completeness"]["frame_completeness_pct"] == 100.0
    assert rec["signature_id"]
    ac = {a["id"]: a["result"] for a in e["results"]["acceptance"]}
    assert ac["AC-2"] == "PASS"
    arts = u.get("/api/data/artifacts", params={"experiment_id": eid}).json()
    assert any(a["kind"] == "recording" and a["verification_status"] == "signed" for a in arts)
    from app.config import settings
    root = settings.recordings_dir / eid
    for f in ("frames.jsonl", "observations.jsonl", "events.jsonl", "manifest.json", "manifest.sig.json", "observations.parquet"):
        assert (root / f).exists(), f
    idx = u.get(f"/api/experiments/{eid}/replay/index").json()
    assert idx["frames"] >= 80 and idx["t_end"] >= 8.0
    assert any(b["label"] == "pytest mark" for b in idx["bookmarks"])
    fr = u.get(f"/api/experiments/{eid}/replay/frames", params={"t": 3.0, "count": 3}).json()["frames"]
    assert len(fr) == 3 and fr[0]["replay"] is True and abs(fr[0]["sim_time_s"] - 3.0) < 0.11 and "controller" in fr[0]
    pf = pil.get(f"/api/experiments/{eid}/replay/frames", params={"t": 3.0}).json()["frames"][0]
    assert "controller" not in pf


@pytest.mark.vv("VV-008")
def test_storage_fault_reported_not_hidden(client, users):
    u = users["engineer"]
    eid = run_experiment(u, ticks=10)
    r = u.post(f"/api/experiments/{eid}/faults", json={"case_id": "FT-STOR-01", "target": "recorder", "intensity_pct": 100, "duration_s": 3})
    assert r.status_code == 200, r.text
    step(u, eid, 20)
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    assert snap["recording"]["frame_completeness_pct"] < 100.0
    step(u, eid, 20)
    stop_and_wait(u, eid)
    e = u.get(f"/api/experiments/{eid}").json()
    ac = {a["id"]: a for a in e["results"]["acceptance"]}
    assert ac["AC-2"]["result"] == "NOT_APPLICABLE"
    assert e["results"]["recording_manifest"]["completeness"]["frame_completeness_pct"] < 100.0
