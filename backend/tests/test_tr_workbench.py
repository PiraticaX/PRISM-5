"""Release 1.1 Phase 5: workbench extensions (TR-14 fusion, TR-19 health trends, TR-20 route safety, TR-27 registry/QIO, catalogue)."""
from __future__ import annotations

import numpy as np
import pytest
from conftest import run_experiment, step, stop_and_wait

from app.research import fusion

META = {"sensor_a.unit": "degC", "sensor_b.unit": "degC", "sensor_a.sigma": "0.2", "sensor_b.sigma": "0.4", "quantity": "lab object"}
M = ["inverse-variance", "arithmetic-mean", "covariance-intersection", "conservative-fallback"]


def _pair(n=2000, drift=0.05, seed=3):
    rng = np.random.default_rng(seed)
    ref = 22 + np.cumsum(rng.normal(0, drift, n)) if drift else np.full(n, 22.0)
    return ref + rng.normal(0, 0.2, n), ref + rng.normal(0, 0.4, n), ref


@pytest.mark.vv("TR-14")
def test_fusion_time_alignment_and_conservative_fallback():
    a, b, ref = _pair()
    r = fusion.run(a, b, ref, META, M)
    ta = next(c for c in r["assumption_checks"] if c["id"] == "TIME_ALIGNMENT")
    assert ta["result"] == "PASS" and ta["lag_samples"] == 0
    assert r["methods"]["conservative-fallback"]["branch_used"] == "inverse-variance"
    assert r["methods"]["inverse-variance"]["coverage_95"] > 0.9
    r = fusion.run(a, b, ref, META, M, clock_skew_samples=6)
    ta = next(c for c in r["assumption_checks"] if c["id"] == "TIME_ALIGNMENT")
    assert ta["result"] == "FAIL" and abs(ta["lag_samples"]) == 6
    assert r["methods"]["inverse-variance"]["status"] == "NO_RESULT" and r["methods"]["arithmetic-mean"]["status"] == "NO_RESULT"
    cf = r["methods"]["conservative-fallback"]
    assert cf["status"] == "OK" and cf["branch_used"] == "covariance-intersection"
    ci = r["methods"]["covariance-intersection"]
    assert ci["coverage_95"] >= 0.9                                    # consistent: never over-confident
    a, b, ref = _pair(drift=0.0)                                       # static object: alignment cannot be established
    r = fusion.run(a, b, ref, META, M)
    assert next(c for c in r["assumption_checks"] if c["id"] == "TIME_ALIGNMENT")["result"] == "UNKNOWN"


@pytest.mark.vv("TR-14")
def test_fusion_api_accepts_new_methods_and_skew(users):
    u = users["engineer"]
    meth = u.get("/api/research/methods").json()["fusion"]
    assert {"covariance-intersection", "conservative-fallback"} <= set(meth)
    g = u.post("/api/data/datasets", json={"family": "LAB-TEMP-PAIR", "seed": 5, "duration_s": 300, "name": "pytest fusion skew"})
    assert g.status_code == 200, g.text
    ds = [g.json()]
    r = u.post("/api/research/fusion/evaluations", json={"dataset_id": ds[0]["id"], "methods": M, "clock_skew_samples": 4})
    assert r.status_code == 200, r.text
    assert r.json()["parameters"]["clock_skew_samples"] == 4
    assert u.post("/api/research/fusion/evaluations", json={"dataset_id": ds[0]["id"], "methods": M, "clock_skew_samples": 99}).status_code == 422


@pytest.mark.vv("TR-20")
def test_route_safety_over_fictional_terrain(users):
    pil = users["pilot"]
    body = {"waypoints": [{"x_m": -20000, "y_m": -12000}, {"x_m": 0, "y_m": 0}, {"x_m": 15000, "y_m": 10000}], "altitude_m": 6000}
    r = pil.post("/api/terrain/worlds/FT-HIGHLANDS-02/route-safety", json=body).json()
    assert r["overall"] in ("CLEAR", "REVIEW") and len(r["legs"]) == 2 and r["notice"].startswith("FICTIONAL")
    assert all(l["lowest_clearance_m"] is not None for l in r["legs"])
    low = pil.post("/api/terrain/worlds/FT-HIGHLANDS-02/route-safety", json={**body, "altitude_m": 1500}).json()
    assert low["overall"] == "CAUTION" and any(l["lowest_clearance_m"] < 150 for l in low["legs"])
    hi_sig = pil.post("/api/terrain/worlds/FT-HIGHLANDS-02/route-safety", json={**body, "position_sigma_m": 900}).json()
    assert min(l["lowest_clearance_m"] for l in hi_sig["legs"]) <= min(l["lowest_clearance_m"] for l in r["legs"])   # more uncertainty, more conservative
    assert pil.post("/api/terrain/worlds/FT-HIGHLANDS-02/route-safety", json={**body, "waypoints": body["waypoints"][:1]}).status_code == 422
    assert pil.post("/api/terrain/worlds/FT-UNKNOWN-9/route-safety", json=body).status_code == 404


@pytest.mark.vv("TR-19")
def test_health_trend_projection_labelled(users):
    u = users["controller"]
    eid = run_experiment(u, "SCN-DEMO-01-R1", ticks=50, title="pytest trends")
    assert u.post(f"/api/experiments/{eid}/conditions", json={"kind": "ENG1_EGT_RISE", "intensity": 1.0}).status_code == 200
    step(u, eid, 600)
    snap = users["pilot"].get(f"/api/experiments/{eid}/snapshot").json()
    tr = {t["source_id"]: t for t in snap["health_trends"]["trends"]}
    egt = tr["ENG-1.EGT"]
    assert egt["significant"] and egt["slope_per_min"] > 0
    if "projection" in egt:
        p = egt["projection"]
        assert p["data_type"] == "PREDICTION" and p["invalidation_rule"] and p["applicability"]
    assert "ENG1_EGT_RISE" not in str(snap)                              # condition label still hidden from the pilot
    stop_and_wait(u, eid)


@pytest.mark.vv("TR-27")
def test_catalogue_release_1_1_entries(users):
    cat = users["engineer"].get("/api/data/sources").json() if users["engineer"].get("/api/data/sources").status_code == 200 else None
    from app.services.catalogue import CATEGORIES
    st = {c[0]: c[3] for c in CATEGORIES}
    assert st["MSDF-NV-01"] == st["MSDF-NV-05"] == st["MSDF-NV-06"] == st["MSDF-NV-07"] == "Generic synthetic representation available"
    assert st["MSDF-NV-14"] == "Reference only" and st["MSDF-NV-10"] == "Reference only"   # exclusions unchanged
    if isinstance(cat, list):
        ids = {c["id"]: c for c in cat}
        if "MSDF-NV-05" in ids:
            assert ids["MSDF-NV-05"]["implementation_status"] == "Generic synthetic representation available"


@pytest.mark.vv("TR-27")
def test_qio_runs_report_measured_peak_memory():
    from app.research import qio
    inst = qio.gen_maxcut(10, seed=4)
    r = qio.run_method("simulated-annealing", inst, seed=1, limit_s=2.0, params={})
    assert r["peak_memory_kb"] > 0 and r["wall_time_ms"] > 0 and r["cpu_time_ms"] >= 0      # measured, not declared
    r2 = qio.run_method("simulated-annealing", inst, seed=1, limit_s=2.0, params={})
    assert r2["objective"] == r["objective"] and r2["solution"] == r["solution"]             # same seed, same result
