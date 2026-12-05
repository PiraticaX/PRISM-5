"""Release 1.1 Phase 4: Scenario Safety Controller (TR-17), situation advisories with human-reviewed safety options (TR-18),
truth isolation of controller conditions (TR-16) and audit (TR-23)."""
from __future__ import annotations

import json

import pytest
from conftest import run_experiment, step, stop_and_wait

from app.simulation.safety_controller import CATALOGUE
from app.simulation.situation_advisories import CATEGORIES


@pytest.fixture(scope="module")
def run(users):
    u = users["controller"]
    eid = run_experiment(u, "SCN-TERRAIN-02-R1", ticks=150, title="pytest safety controller")
    yield eid
    stop_and_wait(u, eid)


@pytest.mark.vv("TR-17")
def test_catalogue_is_finite_bounded_and_restricted(users):
    ctl = users["controller"]
    cat = ctl.get("/api/experiments/safety-controller/catalogue").json()
    kinds = {c["kind"] for c in cat["conditions"]}
    assert kinds == set(CATALOGUE) and len(kinds) == 10 and cat["max_active"] == 8
    for c in cat["conditions"]:
        assert c["post_conditions"] and c["windows"] and c["description"]
        for p in c["params"]:
            assert p["type"] in ("number", "integer", "choice", "text")
            if p["type"] in ("number", "integer"):
                assert p["min"] is not None and p["max"] is not None
    for role in ("pilot", "visitor"):
        assert users[role].get("/api/experiments/safety-controller/catalogue").status_code == 403


@pytest.mark.vv("TR-17")
def test_preview_rejects_out_of_bounds_and_unknown(users, run):
    ctl = users["controller"]
    pv = ctl.post(f"/api/experiments/{run}/safety-controller/preview", json={"kind": "GNSS_DEGRADATION", "params": {"offset_m": 5000}}).json()
    assert pv["valid"] is False and any("offset_m" in e for e in pv["errors"])
    pv = ctl.post(f"/api/experiments/{run}/safety-controller/preview", json={"kind": "JAMMING", "params": {}}).json()
    assert pv["valid"] is False and "unknown condition kind" in pv["errors"][0]
    pv = ctl.post(f"/api/experiments/{run}/safety-controller/preview", json={"kind": "RF_LINK_DEGRADATION", "params": {"bogus": 1}}).json()
    assert pv["valid"] is False
    pv = ctl.post(f"/api/experiments/{run}/safety-controller/preview", json={"kind": "GNSS_OUTAGE", "params": {"duration_s": 30}}).json()
    assert pv["valid"] and pv["affected_windows"] and pv["post_conditions"] and pv["reversible"]
    r = ctl.post(f"/api/experiments/{run}/safety-controller/apply", json={"kind": "GNSS_DEGRADATION", "params": {"offset_m": 5000}})
    assert r.status_code == 422
    assert users["pilot"].post(f"/api/experiments/{run}/safety-controller/apply", json={"kind": "GNSS_OUTAGE"}).status_code == 403


@pytest.mark.vv("TR-17", "TR-23", "TR-28")
def test_apply_post_conditions_observed_clear_and_audit(users, run):
    ctl = users["controller"]
    applied = {}
    for kind, params in [("GNSS_DEGRADATION", {"offset_m": 400, "duration_s": 120}), ("RF_LINK_DEGRADATION", {"duration_s": 120}),
                         ("WEATHER_RELAY_OUTAGE", {"duration_s": 120}), ("NOTICE_FEED_OUTAGE", {"duration_s": 120}),
                         ("TRANSPONDER_OFF", {"duration_s": 120})]:
        r = ctl.post(f"/api/experiments/{run}/safety-controller/apply", json={"kind": kind, "params": params},
                     headers={"Idempotency-Key": f"pytest-sc-{kind}"})
        assert r.status_code == 200, r.text
        applied[kind] = r.json()["id"]
    again = ctl.post(f"/api/experiments/{run}/safety-controller/apply", json={"kind": "GNSS_DEGRADATION", "params": {"offset_m": 400, "duration_s": 120}},
                     headers={"Idempotency-Key": "pytest-sc-GNSS_DEGRADATION"}).json()
    assert again["id"] == applied["GNSS_DEGRADATION"]                       # idempotent replay, not applied twice (TR-28)
    step(ctl, run, 100)
    st = ctl.get(f"/api/experiments/{run}/safety-controller").json()
    by = {a["id"]: a for a in st["active"]}
    for kind, cid in applied.items():
        assert all(c["status"] == "OBSERVED" for c in by[cid]["post_conditions"]), (kind, by[cid]["post_conditions"])
    snap = users["pilot"].get(f"/api/experiments/{run}/snapshot").json()
    assert snap["navigation"]["mode"] != "GNSS+INS"
    assert snap["weather"]["forecast"]["status"] == "UNAVAILABLE" and snap["notices"]["status"] == "UNAVAILABLE"
    raw = json.dumps(snap)
    assert "safety_conditions" not in raw and "SC-00" not in raw and "GNSS_DEGRADATION" not in raw   # pilot never sees the stimulus
    assert ctl.post(f"/api/experiments/{run}/safety-controller/clear", json={}).json()["cleared"] == len(applied)
    step(ctl, run, 60)
    snap = users["pilot"].get(f"/api/experiments/{run}/snapshot").json()
    assert snap["navigation"]["mode"] == "GNSS+INS" and snap["notices"]["status"] == "AVAILABLE"
    ev = users["reviewer"].get("/api/audit/events", params={"experiment_id": run, "limit": 500}).json()
    actions = [e["action"] for e in (ev["events"] if isinstance(ev, dict) else ev)]
    assert actions.count("safety_condition.applied") == len(applied) and "safety_condition.cleared" in actions
    assert "safety_condition.rejected" in actions


@pytest.mark.vv("TR-18", "TR-23")
def test_situation_advisories_options_review_and_receipt_integrity(users, run):
    ctl, pil = users["controller"], users["pilot"]
    assert len(CATEGORIES) == 9
    r = ctl.post(f"/api/experiments/{run}/safety-controller/apply", json={"kind": "RF_LINK_DEGRADATION",
                                                                          "params": {"snr_loss_db": 20, "duration_s": 60}})
    assert r.status_code == 200, r.text
    step(ctl, run, 40)
    snap = pil.get(f"/api/experiments/{run}/snapshot").json()
    adv = next(a for a in snap["advisories"] if a["advisory_type"] == "LINK_DEGRADED")
    assert adv["advisory_category"] == "communication-link" and adv["independent_validation"]["result"] == "CONFIRMED"
    ext = adv["extensions"]
    assert ext["evidence_class"] == "OBSERVATION" and ext["assumptions"] and ext["safety_options"]
    assert "Not commands" in ext["options_note"]
    assert "%" not in adv["explanation"] and "probab" not in json.dumps(adv).lower()
    oid = ext["safety_options"][0]["id"]
    rv = pil.post(f"/api/experiments/{run}/advisories/{adv['receipt_id']}/options/{oid}/review", json={"decision": "CONSIDERED", "note": "pytest"})
    assert rv.status_code == 200, rv.text
    assert pil.post(f"/api/experiments/{run}/advisories/{adv['receipt_id']}/options/{oid}/review",
                    json={"decision": "EXECUTE"}).status_code == 422                     # no execution decision exists
    assert users["visitor"].post(f"/api/experiments/{run}/advisories/{adv['receipt_id']}/options/{oid}/review",
                                 json={"decision": "CONSIDERED"}).status_code == 403
    step(ctl, run, 2)
    snap = pil.get(f"/api/experiments/{run}/snapshot").json()
    adv2 = next(a for a in snap["advisories"] if a["receipt_id"] == adv["receipt_id"])
    assert adv2["option_reviews"][oid]["decision"] == "CONSIDERED"
    rec = pil.get(f"/api/receipts/{adv['receipt_id']}").json()
    assert rec["integrity"]["match"] is True and rec["extensions"]["evidence_class"] == "OBSERVATION"
    assert rec["option_reviews"][0]["decision"] == "CONSIDERED"
    ev = users["reviewer"].get("/api/audit/events", params={"experiment_id": run, "limit": 500}).json()
    assert "advisory.option_reviewed" in [e["action"] for e in (ev["events"] if isinstance(ev, dict) else ev)]


@pytest.mark.vv("TR-22", "TR-16")
def test_recorded_terrain_run_replays_new_products_role_filtered(users):
    ctl, pil = users["controller"], users["pilot"]
    eid = run_experiment(ctl, "SCN-TERRAIN-01-R1", ticks=40, title="pytest replay release 1.1")
    assert ctl.post(f"/api/experiments/{eid}/safety-controller/apply", json={"kind": "NOTICE_FEED_OUTAGE", "params": {"duration_s": 60}}).status_code == 200
    step(ctl, eid, 60)
    assert stop_and_wait(ctl, eid) == "COMPLETED"
    fc = ctl.get(f"/api/experiments/{eid}/replay/frames", params={"t": 8.0}).json()["frames"][0]
    fp = pil.get(f"/api/experiments/{eid}/replay/frames", params={"t": 8.0}).json()["frames"][0]
    for k in ("navigation", "terrain_awareness", "weather", "traffic", "notices", "health_trends", "timing"):
        assert k in fp and k in fc, k
    assert fp["replay"] is True and fp["notices"]["status"] == "UNAVAILABLE"       # the recorded effect replays
    assert fc["controller"]["safety_conditions"]["active"][0]["kind"] == "NOTICE_FEED_OUTAGE"
    raw = json.dumps(fp)
    assert "controller" not in fp and "safety_conditions" not in raw and "NOTICE_FEED_OUTAGE" not in raw
