import copy

import pytest


@pytest.mark.vv("VV-003")
def test_scenario_creation_persists(client, users):
    u = users["engineer"]
    r = u.post("/api/scenarios", json={"name": "Pytest scenario", "workspace_id": "WS-TEST", "base_version_id": "SCN-TEST-01-R1"})
    assert r.status_code == 200
    sid = r.json()["id"]
    v1 = u.get(f"/api/scenario-versions/{sid}-R1").json()
    cfg = copy.deepcopy(v1["config"])
    cfg["duration_s"] = 300
    cfg["environment"]["visibility_km"] = 7.5
    v2 = u.post(f"/api/scenarios/{sid}/versions", json={"config": cfg, "parent_version_id": v1["id"]})
    assert v2.status_code == 200 and v2.json()["revision"] == 2
    back = u.get(f"/api/scenario-versions/{sid}-R2").json()
    assert back["config"]["duration_s"] == 300 and back["config"]["environment"]["visibility_km"] == 7.5
    assert back["config_hash"] != v1["config_hash"]
    assert u.get(f"/api/scenario-versions/{sid}-R1").json()["config"]["duration_s"] == v1["config"]["duration_s"]  # immutable revision


@pytest.mark.vv("VV-004")
def test_invalid_configuration_detected_not_repaired(client, users):
    u = users["engineer"]
    sid = u.post("/api/scenarios", json={"name": "Invalid scen", "workspace_id": "WS-TEST"}).json()["id"]
    cfg = u.get(f"/api/scenario-versions/{sid}-R1").json()["config"]
    cfg["environment"]["visibility_km"] = 900
    cfg["environment"]["turbulence"] = "hurricane"
    cfg["duration_s"] = -5
    v = u.post(f"/api/scenarios/{sid}/versions", json={"config": cfg}).json()
    rep = v["validation_report"]
    assert rep["valid"] is False and len(rep["errors"]) >= 3
    assert v["config"]["environment"]["visibility_km"] == 900  # stored as-is, never silently repaired
    val = u.post(f"/api/scenario-versions/{v['id']}/validate").json()
    assert val["status"] == "draft"
    e = u.post("/api/experiments", json={"scenario_version_id": v["id"]})
    assert e.status_code == 200
    r = u.post(f"/api/experiments/{e.json()['id']}/commands/validate")
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_CONFIGURATION"
    assert u.get(f"/api/experiments/{e.json()['id']}").json()["status"] == "CREATED"


@pytest.mark.vv("VV-004")
def test_demo_workspace_requires_approved_and_separation_of_duties(client, users):
    eng, rev = users["engineer"], users["reviewer"]
    sid = eng.post("/api/scenarios", json={"name": "Demo draft", "workspace_id": "WS-DEMO"}).json()["id"]
    assert eng.post("/api/experiments", json={"scenario_version_id": f"{sid}-R1"}).status_code == 409
    eng.post(f"/api/scenario-versions/{sid}-R1/validate")
    assert rev.post(f"/api/scenario-versions/{sid}-R1/approve", json={"reason": "ok"}).status_code == 200
    assert eng.post("/api/experiments", json={"scenario_version_id": f"{sid}-R1"}).status_code == 200


@pytest.mark.vv("VV-005")
def test_initialisation_loads_approved_configuration(client, users):
    from conftest import run_experiment
    u = users["controller"]
    eid = run_experiment(u, "SCN-DEMO-01-R1", ticks=10)
    e = u.get(f"/api/experiments/{eid}").json()
    sv = u.get("/api/scenario-versions/SCN-DEMO-01-R1").json()
    assert e["config_hash"] == sv["config_hash"] and e["seed"] == sv["config"]["seed"]
    assert e["status"] == "PAUSED" and e["runtime_attached"] is True
    assert e["model_versions"]["simulation"].startswith("GRAM-1")
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    assert snap["environment"]["configured"]["terrain"] == sv["config"]["environment"]["terrain"]
    from conftest import step
    step(u, eid, 10)
    assert abs(u.get(f"/api/experiments/{eid}/snapshot").json()["sim_time_s"] - snap["sim_time_s"] - 1.0) < 1e-6
    u.post(f"/api/experiments/{eid}/commands/stop")
