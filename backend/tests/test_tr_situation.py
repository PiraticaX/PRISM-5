"""Release 1.1 Phase 3: simulation integration, generic sensors, conservative fusion and timing observability.

TR-05/06 weather effects, TR-07/16 truth isolation, TR-10/11 timing, TR-12 generic sensors and navigation,
TR-13 live fusion, TR-20 terrain awareness, TR-21 neutral traffic view.
Laboratory conditions (GNSS bias, outage, tile loss, transponder off) are set directly on the runtime here;
the controller-facing API for them is part of the Scenario Safety Controller (Phase 4).
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest
from conftest import run_experiment, step, stop_and_wait

from app.seed import _scenarios
from app.simulation.runtime import ExperimentRuntime
from app.simulation.scenario_defaults import default_config, validate_config


class _Sink:
    def __getattr__(self, n):
        return lambda *a, **k: "DR-000001" if n == "next_receipt_id" else None


def _rt(scn: str) -> ExperimentRuntime:
    cfg = next(c for sid, *_, c in _scenarios() if sid == scn)
    rt = ExperimentRuntime("EXP-PYTEST01", cfg, cfg["seed"], _Sink(), None)
    rt.state = "RUNNING"
    return rt


def _run(rt: ExperimentRuntime, ticks: int) -> dict:
    for _ in range(ticks):
        rt._tick(0)
    return rt._build_frame()


@pytest.fixture(scope="module")
def highland():
    rt = _rt("SCN-TERRAIN-01")
    return rt, _run(rt, 300)


# ---------------------------------------------------------------- TR-12 navigation
@pytest.mark.vv("TR-12")
def test_navigation_estimate_is_consistent_with_its_declared_uncertainty():
    rt = _rt("SCN-TERRAIN-03")
    z = []
    for i in range(1500):
        rt._tick(0)
        if i > 100 and i % 5 == 0:
            f = rt._build_frame()
            z.append(f["controller"]["truth"]["nav_error_m"] / f["navigation"]["sigma_m"])
    assert f["navigation"]["mode"] == "GNSS+INS" and f["navigation"]["data_type"] == "ESTIMATE"
    z = np.array(z)
    # 2-D error over per-axis sigma: Rayleigh median 1.18, p95 2.45. Must not be over-confident.
    assert np.median(z) <= 1.4 and np.percentile(z, 95) <= 2.8, (np.median(z), np.percentile(z, 95))


@pytest.mark.vv("TR-12")
def test_gnss_bias_is_withheld_and_outage_coasts_on_ins(highland):
    rt, _ = highland
    rt.model.lab["gnss_bias_m"] = 400.0
    f = _run(rt, 60)
    nav = f["navigation"]
    assert nav["mode"] == "INS_ONLY (GNSS WITHHELD)" and nav["innovation_m"] > nav["gate_m"]
    assert "withheld" in nav["reason"]
    assert f["controller"]["truth"]["nav_error_m"] < 30.0          # the biased GNSS did not pull the estimate
    rt.model.lab["gnss_bias_m"] = 0.0
    f = _run(rt, 30)
    assert f["navigation"]["mode"] == "GNSS+INS"                    # re-admitted once consistent again
    rt.model.lab["gnss_outage"] = True
    s0 = _run(rt, 20)["navigation"]["sigma_m"]
    f = _run(rt, 200)
    assert f["navigation"]["mode"] == "INS_ONLY" and f["navigation"]["sigma_m"] > s0
    assert f["subsystems"]["NAV-GNSS.X"]["validity"] == "MISSING"   # suppressed samples count as expected -> missing
    rt.model.lab["gnss_outage"] = False


@pytest.mark.vv("TR-12")
def test_radio_altimeter_not_applicable_above_range_and_cross_checked_low_level():
    hi = _rt("SCN-TERRAIN-01")
    f = _run(hi, 50)
    assert f["subsystems"]["RALT"]["validity"] == "NOT_APPLICABLE" and f["subsystems"]["RALT"]["value"] is None
    assert f["terrain_awareness"]["cross_check"]["status"] == "NOT_APPLICABLE"
    lo = _rt("SCN-TERRAIN-03")
    f = _run(lo, 100)
    assert f["subsystems"]["RALT"]["validity"] == "VALID"
    assert f["terrain_awareness"]["cross_check"]["status"] == "AGREE"


# ---------------------------------------------------------------- TR-13 fusion
@pytest.mark.vv("TR-13")
def test_live_fusion_inverse_variance_and_withheld_on_conflict(highland):
    rt, f = highland
    fu = f["instruments"]["ALT"]["fusion"]
    assert fu["method"] == "INVERSE_VARIANCE" and fu["data_type"] == "ESTIMATE"
    assert math.isclose(sum(fu["contributions"].values()), 1.0, abs_tol=1e-3)
    assert fu["sigma"] < min(rt.sources[s].sigma for s in fu["contributions"])
    assert fu["assumptions"] and set(fu["normalized_residuals"]) == set(fu["contributions"])
    rt.conflicts.add("ALT")
    ins = rt._instrument("ALT")
    rt.conflicts.discard("ALT")
    assert ins["validity"] == "CONFLICTING"
    assert ins["fusion"]["method"] == "WITHHELD" and ins["fusion"]["value"] is None


# ---------------------------------------------------------------- TR-20 terrain awareness
@pytest.mark.vv("TR-20")
def test_terrain_awareness_projection_and_tile_unavailable(highland):
    rt, _ = highland
    f = _run(rt, 30)
    ta = f["terrain_awareness"]
    assert ta["status"] == "AVAILABLE" and ta["notice"] == "FICTIONAL PROCEDURAL TERRAIN"
    assert ta["assessment"] in ("CLEAR", "REVIEW", "CAUTION") and ta["assessment_basis"]
    pr = ta["projection"]
    assert pr["data_type"] == "PREDICTION" and pr["invalidation_rule"] and len(pr["points"]) == 12
    assert all(p["band_m"] > 0 for p in pr["points"])
    assert ta["terrain_conservative_m"] >= ta["terrain_elevation_m"]
    rt.model.lab["tiles_unavailable"].add(ta["tile_id"])
    ta2 = _run(rt, 1)["terrain_awareness"]
    rt.model.lab["tiles_unavailable"].clear()
    assert ta2["status"] == "UNAVAILABLE" and "unavailable" in ta2["reason"] and "height_above_terrain_m" not in ta2


# ---------------------------------------------------------------- TR-21 traffic
@pytest.mark.vv("TR-21")
def test_neutral_traffic_tracks_from_sensing_and_non_cooperative_fallback(highland):
    rt, f = highland
    tr = f["traffic"]
    assert tr and all(t["classification"] == "NEUTRAL CIVIL (synthetic)" and t["data_type"] == "DERIVED" for t in tr)
    assert all(t["cpa"]["data_type"] == "PREDICTION" for t in tr if "cpa" in t)
    for t in tr:
        assert {"x_m", "y_m", "sigma_m", "status", "sources"} <= set(t) and "turn_dps" not in t
    truth = {t["id"]: t for t in f["controller"]["truth"]["traffic"]}
    for t in tr:
        if t["cooperative"] and t["status"] == "VALID":
            g = truth[t["track_id"]]
            assert math.hypot(t["x_m"] - g["x_m"], t["y_m"] - g["y_m"]) < 5 * t["sigma_m"] + 100
    rt.model.lab["transponder_off"].update(truth)              # all transponders off: range-bearing tracks only
    f2 = _run(rt, 250)
    rt.model.lab["transponder_off"].clear()
    assert f2["traffic"] and all(not t["cooperative"] and t["alt_m"] is None and t["sources"] for t in f2["traffic"])
    fresh = _rt("SCN-TERRAIN-01")                                # transponders off from the start: anonymous tracks
    fresh.model.lab["transponder_off"].update(tf["id"] for tf in fresh.model.traffic)
    f3 = _run(fresh, 100)
    assert f3["traffic"] and all(t["track_id"].startswith("NC-") and not t["cooperative"] for t in f3["traffic"])


# ---------------------------------------------------------------- TR-05/06 weather
@pytest.mark.vv("TR-06")
def test_weather_view_labels_and_relay_outage(highland):
    rt, f = highland
    w = f["weather"]
    assert w["dynamic"] is True and w["forecast"]["data_type"] == "PREDICTION" and w["forecast"]["invalidation_rule"]
    assert w["icing_proxy"]["data_type"] in ("ESTIMATE", "UNAVAILABLE")
    assert w["turbulence_index"]["data_type"] in ("DERIVED", "UNAVAILABLE")
    assert w["observed"]["QNH"]["validity"] == "VALID"
    rt.model.weather.relay_available = False
    rt.model.lab["relay_outage"] = True
    f2 = _run(rt, 30)
    rt.model.weather.relay_available = True
    rt.model.lab["relay_outage"] = False
    assert f2["weather"]["forecast"]["status"] == "UNAVAILABLE" and f2["weather"]["forecast"].get("cells") is None
    static = ExperimentRuntime("EXP-PYTEST02", default_config(), 1, _Sink(), None)
    static.state = "RUNNING"
    assert _run(static, 5)["weather"]["forecast"]["status"] == "NOT_APPLICABLE"


# ---------------------------------------------------------------- TR-11 timing (runtime)
@pytest.mark.vv("TR-11")
def test_latency_summary_is_measured_with_budget_label(highland):
    rt, _ = highland
    s = rt.latency_summary()
    assert s["budget_ms"] == 40.0 and s["budget_label"] == "laboratory budget, not a claim"
    assert s["stages"]["total_server"]["n"] >= 5 and s["stages"]["total_server"]["p95"] > 0
    assert s["stages"]["transport"]["status"] == "NOT_MEASURED"              # no client reports: no number invented
    assert s["verdict"] in ("WITHIN", "EXCEEDED") and "server" in s["verdict_basis"]
    r = rt.client_timing("c1", {"transport_ms": -5.0, "render_ms": 3.0, "clock_offset_ms": 50.0, "rtt_ms": 10.0})
    assert any("skew" in w for w in r["warnings"]) and any("offset" in w for w in r["warnings"])


# ---------------------------------------------------------------- API level: TR-07/16, TR-10/11, scenario validation
@pytest.mark.vv("TR-16", "TR-10")
def test_pilot_frame_has_situation_products_but_no_truth(users):
    ctl, pil = users["controller"], users["pilot"]
    eid = run_experiment(ctl, "SCN-TERRAIN-01-R1", ticks=40, title="pytest situation")
    fp = pil.get(f"/api/experiments/{eid}/snapshot").json()
    fc = ctl.get(f"/api/experiments/{eid}/snapshot").json()
    for k in ("navigation", "terrain_awareness", "weather", "timing", "traffic"):
        assert k in fp
    assert "controller" not in fp and fp["position"]["data_type"] == "ESTIMATE"
    raw = json.dumps(fp)
    for secret in ("weather_reference", "nav_error_m", "ins_drift_m", "lab_conditions", "truth_traffic_id", "terrain_spec"):
        assert secret not in raw
    assert fc["controller"]["truth"]["weather_reference"]["data_type"] == "REFERENCE_TRUTH"
    vis = users["visitor"].get(f"/api/experiments/{eid}/snapshot")
    assert vis.status_code in (200, 403)
    if vis.status_code == 200:
        assert "controller" not in vis.json()
    # timing endpoints
    t = pil.get("/api/system/time").json()
    assert isinstance(t["wall_time"], float)
    r = pil.post(f"/api/experiments/{eid}/timing", json={"client_id": "pytest-1", "frame_seq": 3, "transport_ms": 4.0,
                                                           "render_ms": 6.0, "end_to_end_ms": 15.0, "clock_offset_ms": 1.0, "rtt_ms": 8.0})
    assert r.status_code == 200, r.text
    assert pil.post(f"/api/experiments/{eid}/timing", json={"client_id": "bad id!"}).status_code == 422
    lat = ctl.get(f"/api/experiments/{eid}/latency").json()
    assert lat["budget_label"] == "laboratory budget, not a claim" and lat["stages"]["end_to_end"]["n"] >= 1
    stop_and_wait(ctl, eid)


@pytest.mark.vv("TR-07")
def test_scenario_validation_for_worlds_and_weather_and_unregistered_world(users):
    c = default_config()
    c["weather"] = {"cells": 20, "kinds": ["tornado"], "bogus": 1}
    errs = validate_config(c)["errors"]
    assert any("weather.cells" in e for e in errs) and any("weather.kinds" in e for e in errs) and any("unknown weather" in e for e in errs)
    c = default_config()
    c["environment"]["terrain"] = "Real-Place"
    assert not validate_config(c)["valid"]
    c["environment"]["terrain"] = "FT-NOT-REGISTERED-9"
    assert validate_config(c)["valid"]                 # syntactically valid; registration is checked at initialise
    ctl = users["controller"]
    sc = ctl.post("/api/scenarios", json={"name": "pytest unregistered world", "workspace_id": "WS-TEST"})
    assert sc.status_code == 200, sc.text
    v = ctl.post(f"/api/scenarios/{sc.json()['id']}/versions", json={"config": c})
    assert v.status_code == 200, v.text
    vid = v.json()["id"]
    assert ctl.post(f"/api/scenario-versions/{vid}/validate").json()["validation_report"]["valid"]
    e = ctl.post("/api/experiments", json={"scenario_version_id": vid, "title": "pytest unregistered world"})
    assert e.status_code == 200, e.text
    eid = e.json()["id"]
    assert ctl.post(f"/api/experiments/{eid}/commands/validate").status_code == 200
    r = ctl.post(f"/api/experiments/{eid}/commands/initialise")
    assert r.status_code == 404 and r.json()["error"]["code"] == "TERRAIN_NOT_FOUND"     # explicit failure, no silent fallback


@pytest.mark.vv("TR-12")
def test_recorded_terrain_run_passes_noise_tests_and_ins_drift_bound(users):
    u = users["controller"]
    eid = run_experiment(u, "SCN-TERRAIN-03-R1", ticks=50, title="pytest terrain sensor validation")
    step(u, eid, 1250)
    rep = u.post(f"/api/experiments/{eid}/sensor-data/validate").json()
    checks = {c["id"]: c for c in rep["physical_checks"]}
    assert checks["PHY-INS-DRIFT"]["result"] == "PASS", checks["PHY-INS-DRIFT"]
    by = {s["source_id"]: s for s in rep["per_source"]} if "per_source" in rep else {}
    if by:
        assert by["NAV-INS.X"]["result"] == "NOT_APPLICABLE"
        assert by["NAV-GNSS.X"]["result"] == "PASS"
    assert rep["noise_model_result"] == "PASS", rep.get("failed")
    stop_and_wait(u, eid)
