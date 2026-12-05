import pytest

from conftest import run_experiment, step, stop_and_wait


def _src(snap, sid):
    return next(s for s in snap["sources"] if s["id"] == sid)


def _inject(u, eid, case, target, pct=100, dur=10):
    r = u.post(f"/api/experiments/{eid}/faults", json={"case_id": case, "target": target, "intensity_pct": pct, "duration_s": dur})
    assert r.status_code == 200, r.text
    return r.json()["result_id"]


@pytest.fixture(scope="module")
def exp(users):
    u = users["engineer"]  # fault.inject.test only: must work in the test workspace
    eid = run_experiment(u, ticks=30)
    yield u, eid
    stop_and_wait(u, eid)


@pytest.mark.vv("VV-009")
def test_missing_data_labelled_missing(exp, users):
    u, eid = exp
    _inject(u, eid, "FT-AVAIL-01", "ADC-2.IAS", 100, 10)
    step(u, eid, 40)
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    s = _src(snap, "ADC-2.IAS")
    assert s["status"] == "MISSING"
    ias = snap["instruments"]["IAS"]
    assert ias["validity"] != "VALID" or ias.get("sources") != ["ADC-2.IAS"]
    receipts = u.get(f"/api/experiments/{eid}/receipts").json()
    r = next(r for r in receipts if r["advisory_type"] == "OBSERVATION_UNAVAILABLE" and "ADC-2.IAS" in r["title"] + str(r["missing_information"]))
    assert r["independent_validation"]["result"] in ("CONFIRMED", "NOT_CONFIRMED")
    assert r["missing_information"]
    assert r["record_hash"] and len(r["record_hash"]) == 96
    pil = users["pilot"]
    assert pil.get(f"/api/receipts/{r['receipt_id']}").json()["integrity"]["match"] is True


@pytest.mark.vv("VV-009")
def test_missing_never_zero_filled(exp):
    u, eid = exp
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    for sid, v in snap["subsystems"].items():
        if v and v["validity"] == "MISSING":
            assert v["value"] is None


@pytest.mark.vv("VV-010")
def test_invalid_records_rejected_and_quarantined(exp, users):
    u, eid = exp
    _inject(u, eid, "FT-INTEG-01", "ENG-1.EGT", 100, 5)
    step(u, eid, 25)
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    assert snap["quality"]["rejected"] > 0
    assert _src(snap, "ENG-1.EGT")["status"] in ("INVALID", "MISSING")
    q = u.get(f"/api/experiments/{eid}/observations", params={"source_id": "ENG-1.EGT", "validity": "INVALID"}).json()
    assert q and all(o["accepted"] is False and o["rejection_reasons"] for o in q)
    pil = users["pilot"]
    assert pil.get(f"/api/experiments/{eid}/observations/{q[0]['observation_id']}").status_code in (403, 404)
    fr = u.get(f"/api/experiments/{eid}/fault-results").json()
    integ = next(f for f in fr if f["test_case_id"] == "FT-INTEG-01")
    assert integ["affected_records"] > 0 and integ["detected_records"] == integ["affected_records"]


@pytest.mark.vv("VV-011")
def test_stale_observation_status(exp):
    u, eid = exp
    step(u, eid, 30)
    _inject(u, eid, "FT-TEMP-01", "AHRS-1.PITCH", 100, 6)
    step(u, eid, 20)
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    assert _src(snap, "AHRS-1.PITCH")["status"] == "STALE"
    assert snap["quality"]["stale"] > 0


@pytest.mark.vv("VV-012")
def test_conflicting_evidence_explicit(exp):
    u, eid = exp
    step(u, eid, 60)
    _inject(u, eid, "FT-CONS-01", "HYD-A.P2", 100, 8)
    step(u, eid, 30)
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    assert _src(snap, "HYD-A.P1")["status"] == "CONFLICTING" and _src(snap, "HYD-A.P2")["status"] == "CONFLICTING"
    assert "HYD-A.P" in snap["quality"]["conflicts"]
    ev = u.get(f"/api/experiments/{eid}/events", params={"layer": "quality"}).json()
    assert any(e["kind"] == "CONFLICT_DETECTED" for e in ev)
    assert any(a["advisory_type"] == "MEASUREMENT_INCONSISTENCY" for a in snap["advisories"])


@pytest.mark.vv("VV-010")
def test_signature_calibration_duplicate_faults(exp):
    u, eid = exp
    step(u, eid, 80)
    _inject(u, eid, "FT-SEC-01", "ENG-2.N1", 100, 4)
    _inject(u, eid, "FT-CAL-01", "LAB-TEMP-01", 100, 6)
    _inject(u, eid, "FT-ORDER-01", "ELEC.DCV", 100, 4)
    step(u, eid, 30)
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    assert snap["quality"]["auth_failures"] > 0
    assert snap["quality"]["duplicate"] > 0
    assert _src(snap, "LAB-TEMP-01")["status"] == "UNCALIBRATED"


@pytest.mark.vv("VV-022")
def test_service_interruption_reported(exp, users):
    u, eid = exp
    step(u, eid, 60)
    _inject(u, eid, "FT-SVC-01", "ecop", 100, 5)
    step(u, eid, 2)
    r = users["pilot"].post("/api/ecop/ask", json={"question": "What changed?", "experiment_id": eid})
    assert r.status_code == 503 and r.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    assert snap["services"]["ecop"].startswith("UNAVAILABLE")
    assert snap["instruments"]["IAS"]["value"] is not None  # core display unaffected
    step(u, eid, 60)
    r2 = users["pilot"].post("/api/ecop/ask", json={"question": "What changed?", "experiment_id": eid})
    assert r2.status_code == 200
    a = r2.json()
    assert a["statements"] and all(s["kind"] in ("FACT", "ESTIMATE", "PREDICTION", "UNCERTAINTY", "UNAVAILABLE") for s in a["statements"])
    assert a["model"]["type"].startswith("deterministic")


@pytest.mark.vv("VV-022")
def test_crypto_service_interruption(exp, users):
    u, eid = exp
    _inject(u, eid, "FT-SVC-01", "crypto", 100, 3)
    step(u, eid, 2)
    r = users["engineer"].post("/api/crypto/test-suite")
    assert r.status_code == 503
    step(u, eid, 40)


def test_fuel_estimates_labelled(exp):
    u, eid = exp
    snap = u.get(f"/api/experiments/{eid}/snapshot").json()
    f = snap["fuel"]
    if "endurance" in f:
        assert f["endurance"]["data_type"] == "ESTIMATED" and f["at_scenario_end"]["data_type"] == "PREDICTED"
    for s in snap["subsystems"].values():
        if s:
            assert s["data_type"] in ("SIMULATED_OBSERVATION", "MEASURED", "UNAVAILABLE", "NOT_APPLICABLE")


@pytest.mark.vv("VV-009")
def test_availability_bounded_and_counts_consistent(users):
    """Availability is accepted / scheduled records, so it can never exceed 100 %, including at run start."""
    u = users["controller"]
    eid = run_experiment(u, "SCN-DEMO-01-R1", ticks=1)
    q = u.get(f"/api/experiments/{eid}/snapshot").json()["quality"]
    assert q["accepted"] <= q["expected_records"]
    assert 0.0 <= q["availability_pct"] <= 100.0
    step(u, eid, 40)
    q = u.get(f"/api/experiments/{eid}/snapshot").json()["quality"]
    assert q["accepted"] <= q["expected_records"]
    assert 95.0 <= q["availability_pct"] <= 100.0
    stop_and_wait(u, eid)
