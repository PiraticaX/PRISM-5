"""Flight commands, recorded sensor-data export, and statistical / physical validation of synthetic sensor data."""
import csv
import io

import pyarrow.parquet as pq
import pytest

from conftest import run_experiment, step, stop_and_wait


@pytest.fixture(scope="module")
def clean_run(users):
    """A paused DEMO run with a commanded climb and turn, ~150 s of stepped data, no anomalies."""
    u = users["controller"]
    eid = run_experiment(u, "SCN-DEMO-01-R1", ticks=50, title="pytest sensor data clean")
    r = u.post(f"/api/experiments/{eid}/flight-command", json={"altitude_ft": 14000, "heading_deg": 180, "ias_kt": 260})
    assert r.status_code == 200, r.text
    step(u, eid, 1450)
    return eid


def test_flight_command_steers_aircraft_and_is_controlled(users, clean_run):
    ctl, pil, vis = users["controller"], users["pilot"], users["visitor"]
    snap = ctl.get(f"/api/experiments/{clean_run}/snapshot").json()
    ap = snap["autopilot"]
    assert ap["mode"] == "COMMAND" and ap["altitude_ft"] == 14000 and ap["heading_deg"] == 180 and ap["data_type"] == "COMMANDED"
    assert abs(((snap["instruments"]["HDG"]["value"] - 180 + 180) % 360) - 180) < 3      # turned onto the commanded heading
    assert snap["instruments"]["ALT"]["value"] > 6000                                    # climbing away from the 3000 m plan leg
    assert snap["controller"]["truth"]["target"]["mode"] == "COMMAND"
    # pilot may select targets (autopilot); visitor may not; envelope enforced server-side
    assert pil.post(f"/api/experiments/{clean_run}/flight-command", json={"heading_deg": 90}).status_code == 200
    assert vis.post(f"/api/experiments/{clean_run}/flight-command", json={"heading_deg": 90}).status_code == 403
    assert ctl.post(f"/api/experiments/{clean_run}/flight-command", json={"altitude_ft": 60000}).status_code == 422
    assert ctl.post(f"/api/experiments/{clean_run}/flight-command", json={}).status_code == 422
    r = pil.post(f"/api/experiments/{clean_run}/flight-command/clear")
    assert r.status_code == 200 and r.json()["mode"] == "FLIGHT_PLAN"
    # restore the commanded targets for the remaining tests' data
    assert ctl.post(f"/api/experiments/{clean_run}/flight-command", json={"altitude_ft": 14000, "heading_deg": 180, "ias_kt": 260}).status_code == 200
    audit = users["reviewer"].get("/api/audit/events", params={"experiment_id": clean_run, "limit": 200}).json()
    events = audit["events"] if isinstance(audit, dict) else audit
    acts = {e["action"] for e in events}
    assert {"flight.command", "flight.plan_resumed"} <= acts


def test_sensor_export_csv_parquet_and_truth_restriction(users, clean_run):
    ctl, pil = users["controller"], users["pilot"]
    r = ctl.get(f"/api/experiments/{clean_run}/sensor-data/export", params={"format": "csv", "sources": "ADC-1.IAS"})
    assert r.status_code == 200, r.text
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows and all(x["source_id"] == "ADC-1.IAS" for x in rows)
    assert "truth_value" not in rows[0] and rows[0]["data_type"] == "SIMULATED_OBSERVATION"
    assert "SYNTHETIC" in r.headers["x-prism-data-notice"]
    r = ctl.get(f"/api/experiments/{clean_run}/sensor-data/export", params={"format": "csv", "include_truth": "true", "sources": "ADC-1.IAS"})
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert all(abs(float(x["value"]) - float(x["truth_value"]) - float(x["error"])) < 1e-9 for x in rows)
    assert float(rows[0]["declared_sigma"]) == 0.8
    r = ctl.get(f"/api/experiments/{clean_run}/sensor-data/export", params={"format": "parquet"})
    t = pq.read_table(io.BytesIO(r.content))
    assert t.num_rows > 10000 and b"prism.notice" in t.schema.metadata
    # pilot: no export permission; and nobody without truth.view gets truth columns
    assert pil.get(f"/api/experiments/{clean_run}/sensor-data/export").status_code == 403
    assert users["visitor"].get(f"/api/experiments/{clean_run}/sensor-data/export").status_code == 403
    assert ctl.get(f"/api/experiments/{clean_run}/sensor-data/export", params={"format": "xlsx"}).status_code == 422


def test_clean_synthetic_data_passes_noise_model_and_physics(users, clean_run):
    rep = users["engineer"].post(f"/api/experiments/{clean_run}/sensor-data/validate").json()
    assert rep["noise_model_result"] == "PASS", rep["failed"]
    assert rep["sources_tested"] >= 40 and rep["sources_passed"] == rep["sources_tested"]
    assert rep["physical_consistency_result"] == "PASS", [c for c in rep["physical_checks"] if c["result"] != "PASS"]
    assert rep["overall"] == "PASS" and rep["anomaly_signatures"] == []
    assert {c["id"] for c in rep["physical_checks"]} >= {"PHY-ALT-VS", "PHY-FUEL", "RED-ADC-1.IAS"}
    assert users["pilot"].post(f"/api/experiments/{clean_run}/sensor-data/validate").status_code == 403


@pytest.mark.vv("VV-012")
def test_validation_detects_and_attributes_injected_anomalies(users):
    """A sub-tolerance conflict (missed by live validation, KL-12) and a fuel leak must be found by the offline
    checks, which use observations only, and attributed to the hidden labels; the generator itself still passes."""
    u = users["controller"]
    eid = run_experiment(u, "SCN-DEMO-01-R1", ticks=50, title="pytest sensor data anomalies")
    assert u.post(f"/api/experiments/{eid}/faults", json={"case_id": "FT-CONS-01", "target": "HYD-A.P2", "intensity_pct": 30,
                                                          "duration_s": 60}).status_code == 200
    assert u.post(f"/api/experiments/{eid}/conditions", json={"kind": "FUEL_LEAK_L", "intensity": 0.6}).status_code == 200
    step(u, eid, 1450)
    rep = u.post(f"/api/experiments/{eid}/sensor-data/validate").json()
    checks = {c["id"]: c for c in rep["physical_checks"]}
    assert checks["RED-HYD-A.P1"]["result"] == "FAIL" and "FT-CONS-01" in checks["RED-HYD-A.P1"]["anomaly_labels_on_inputs"]
    assert checks["PHY-FUEL"]["result"] == "FAIL" and "CONDITION:FUEL_LEAK_L" in checks["PHY-FUEL"]["anomaly_labels_on_inputs"]
    assert checks["PHY-ALT-VS"]["result"] == "PASS"
    assert rep["noise_model_result"] == "PASS" and rep["unexplained_inconsistencies"] == []
    sig = {s["label"]: s for s in rep["anomaly_signatures"]}
    assert sig["FT-CONS-01"]["flagged_pct"] == 0.0 and sig["FT-CONS-01"]["mean_error_sigma"] > 5
    stop_and_wait(u, eid)
    # after completion the recording (incl. restricted truth stream) is still exportable and validatable
    assert u.post(f"/api/experiments/{eid}/sensor-data/validate").json()["physical_consistency_result"] == "FAIL"
