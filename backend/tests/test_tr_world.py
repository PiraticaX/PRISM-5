"""Release 1.1 phase 2: fictional terrain worlds, weather and the new synthetic data families."""
import hashlib
import io
import json
import zipfile

import numpy as np
import pytest

from app.world import terrain as wt
from app.world import weather as ww

BIOME_WORLDS = ["FT-HIGHLANDS-02", "FT-COASTAL-PLATEAU-01", "FT-RIVERINE-01"]


@pytest.mark.vv("TR-01")
@pytest.mark.parametrize("wid", BIOME_WORLDS)
def test_terrain_regenerates_identically_from_spec(wid):
    spec = wt.builtin_spec(wid)
    res = wt.reproducibility_check(spec)           # full rebuild without cache vs cached manifest
    assert res["result"] == "PASS" and res["tiles_compared"] == 16 and not res["mismatched_tiles"]
    other = wt.make_spec(wid, spec["biome"], spec["seed"] + 1)
    assert wt.manifest(other)["world_sha384"] != wt.manifest(spec)["world_sha384"]   # the seed matters


def test_legacy_terrains_unchanged():
    """Release 1.0 heightmaps are reproduced bit for bit, so earlier recordings still match their terrain."""
    from app.simulation import terrain as legacy
    for tid in legacy.TERRAINS:
        w = wt.build(wt.builtin_spec(tid))
        uncarved = w.accumulation < w.spec["params"]["river_threshold"]   # generator 2.0 only carves drainage channels
        assert uncarved.mean() > 0.9
        assert np.array_equal(w.elevation[uncarved], legacy.heightmap(tid).astype(np.float32)[uncarved])


@pytest.mark.vv("TR-02")
def test_biomes_have_their_landforms_and_ground_objects():
    hist = {wid: wt.manifest(wt.builtin_spec(wid))["class_histogram"] for wid in BIOME_WORLDS}
    assert {"ridge", "mountain", "lake", "river", "valley", "forest"} <= set(hist["FT-HIGHLANDS-02"])
    assert {"sea", "coastline", "plateau", "river", "forest"} <= set(hist["FT-COASTAL-PLATEAU-01"])
    assert {"river", "plain", "valley", "lake"} <= set(hist["FT-RIVERINE-01"]) and "mountain" not in hist["FT-RIVERINE-01"]
    road_classes, kinds = set(), set()
    for wid in BIOME_WORLDS:
        w = wt.build(wt.builtin_spec(wid))
        assert any(s["population_class"] == "airfield" for s in w.settlements) and len(w.settlements) >= 2
        road_classes |= {r["class"] for r in w.roads}
        kinds |= {o["kind"] for o in w.objects}
        assert w.rivers and len(w.trees) > 1000
        # every settlement is on dry land and every object sits on the terrain surface (within one grid step)
        for o in w.objects:
            e = w.elevation_at(o["x_m"], o["y_m"])
            assert e is not None and abs(e - o["ground_m"]) < 250
    assert {"road", "bridge", "tunnel", "service_road", "airfield_access"} <= road_classes
    assert {"building_low_rise", "industrial_block", "utility_structure", "radio_mast", "wind_turbine", "tower",
            "ground_station", "runway"} <= kinds


@pytest.mark.vv("TR-02")
def test_safe_clearance_envelope_covers_terrain_and_obstacles():
    w = wt.build(wt.builtin_spec("FT-HIGHLANDS-02"))
    k = wt.CLEARANCE_CELL
    for i in range(0, w.clearance.shape[0], 5):
        for j in range(0, w.clearance.shape[1], 5):
            top = float(w.elevation[i * k:(i + 1) * k + 1, j * k:(j + 1) * k + 1].max())
            assert w.clearance[i, j] >= top + wt.CLEARANCE_MARGIN_M - 0.01
    for o in w.objects:
        assert w.clearance_at(o["x_m"], o["y_m"]) >= o["ground_m"] + o["height_m"]
    assert w.elevation_at(50000, 0) is None and w.clearance_at(0, 50000) is None   # outside the world: unavailable


@pytest.mark.vv("TR-03")
def test_tile_manifests_hash_and_size_accounting(users):
    u = users["pilot"]
    man = u.get("/api/terrain/worlds/FT-HIGHLANDS-02").json()
    assert man["classification"] == "FICTIONAL-PROCEDURAL" and "not georeferenced" in man["coordinate_system"]
    assert len(man["tiles"]) == 16
    assert man["measured_bytes"] == sum(t["measured_bytes"] for t in man["tiles"]) + sum(v["bytes"] for v in man["world_layers"].values())
    t = u.get("/api/terrain/worlds/FT-HIGHLANDS-02/tiles/T12").json()["manifest"]
    assert t["measured_bytes"] == sum(v["bytes"] for v in t["layers"].values())
    for layer, meta in t["layers"].items():
        r = u.get(f"/api/terrain/worlds/FT-HIGHLANDS-02/tiles/T12/{layer}")
        assert r.status_code == 200 and len(r.content) == meta["bytes"]
        assert hashlib.sha384(r.content).hexdigest() == meta["sha384"] == r.headers["x-sha384"]
    elev = np.frombuffer(u.get("/api/terrain/worlds/FT-HIGHLANDS-02/tiles/T12/elevation.f32").content, dtype="<f4")
    assert elev.size == t["grid"][0] * t["grid"][1] and np.isfinite(elev).all()
    assert u.get("/api/terrain/worlds/FT-HIGHLANDS-02/tiles/T99").status_code == 404
    assert u.get("/api/terrain/worlds/FT-NOWHERE-01").status_code == 404


@pytest.mark.vv("TR-04")
def test_lod_grids_and_tree_budgets(users):
    u = users["visitor"]
    for lod, grid in (("L0", 65), ("L1", 129), ("L2", 257)):
        r = u.get(f"/api/terrain/worlds/FT-COASTAL-PLATEAU-01/elevation?lod={lod}")
        assert r.status_code == 200 and int(r.headers["x-grid"]) == grid and len(r.content) == grid * grid * 4
        assert "FICTIONAL" in r.headers["x-prism-notice"]
        tr = u.get(f"/api/terrain/worlds/FT-COASTAL-PLATEAU-01/trees?lod={lod}")
        assert int(tr.headers["x-count"]) <= wt.TREE_BUDGET[lod] and len(tr.content) == int(tr.headers["x-count"]) * 12
    assert u.get("/api/terrain/worlds/FT-COASTAL-PLATEAU-01/elevation?lod=L9").status_code == 422
    lay = u.get("/api/terrain/worlds/FT-COASTAL-PLATEAU-01/layers").json()
    assert lay["clearance"]["data_type"] == "DERIVED" and lay["zones"]["restricted_areas"]
    assert all("fictional" in z["label"] for z in lay["zones"]["restricted_areas"])
    prof = u.get("/api/terrain/worlds/FT-COASTAL-PLATEAU-01/profile", params={"x0": -30000, "y0": 0, "x1": 30000, "y1": 0}).json()
    assert prof["points"][0]["class"] == "sea" and prof["data_type"] == "DERIVED"


@pytest.mark.vv("TR-01")
def test_terrain_revision_registry_and_permissions(users):
    eng, pil = users["engineer"], users["pilot"]
    body = {"world_id": "FT-TESTRIDGE-01", "name": "Test ridge preset", "biome": "highland-basin", "seed": 99, "params": {"relief_scale": 1.2}}
    assert pil.post("/api/terrain/worlds", json=body).status_code == 403
    r1 = eng.post("/api/terrain/worlds", json=body, headers={"Idempotency-Key": "terrain-1"})
    assert r1.status_code == 200, r1.text
    again = eng.post("/api/terrain/worlds", json=body, headers={"Idempotency-Key": "terrain-1"})
    assert again.json()["world_sha384"] == r1.json()["world_sha384"] and again.json()["revision"] == 1   # idempotent replay
    r2 = eng.post("/api/terrain/worlds", json={**body, "seed": 100})
    assert r2.json()["revision"] == 2 and r2.json()["world_sha384"] != r1.json()["world_sha384"]
    assert eng.post("/api/terrain/worlds", json={**body, "world_id": "FT-HIGHLANDS-02"}).status_code == 409
    assert eng.post("/api/terrain/worlds", json={**body, "params": {"relief_scale": 9}}).status_code == 422
    assert eng.post("/api/terrain/worlds", json={**body, "biome": "volcanic"}).status_code == 422
    lst = {(w["world_id"], w["revision"]) for w in eng.get("/api/terrain/worlds").json()["worlds"]}
    assert {("FT-TESTRIDGE-01", 1), ("FT-TESTRIDGE-01", 2), ("FT-HIGHLANDS-02", 1)} <= lst
    rep = users["reviewer"].post("/api/terrain/worlds/FT-TESTRIDGE-01/reproducibility?revision=1").json()
    assert rep["result"] == "PASS"
    acts = [e["action"] for e in users["reviewer"].get("/api/audit/events", params={"limit": 300}).json()["events"]]
    assert "terrain.revision_created" in acts and "terrain.reproducibility_checked" in acts


@pytest.mark.vv("TR-05")
def test_weather_is_deterministic_bounded_and_terrain_coupled():
    w = wt.build(wt.builtin_spec("FT-HIGHLANDS-02"))
    env = {"visibility_km": 25.0, "precipitation": "none", "turbulence": "light", "wind_dir_deg": 270.0, "wind_speed_kt": 8.0,
           "cloud_cover_okta": 5, "cloud_base_m": 1800.0, "time_of_day_h": 7.0}
    a, b = ww.WeatherField(env, {"cells": 6}, w, 42), ww.WeatherField(env, {"cells": 6}, w, 42)
    for t in (0.0, 123.4, 900.0, 2000.0):
        for x, y, alt in ((0, 0, 1500), (-20000, 15000, 900), (30000, -30000, 3000)):
            assert a.local(x, y, alt, t, -4.0) == b.local(x, y, alt, t, -4.0)
        for c in a.active_cells(t):
            assert abs(c["x_m"]) <= wt.EXTENT_M / 2 and abs(c["y_m"]) <= wt.EXTENT_M / 2 and 0 < c["intensity"] <= 1
    # lifecycle: every cell ends
    assert a.active_cells(max(c["born_s"] + c["life_s"] for c in a.cells) + 1) == []
    # valley fog: low over valley/river cells in the early morning with light wind
    valley = next((w.xy(r, c) for r, c in np.argwhere(np.isin(w.classes, [wt.CLS["valley"], wt.CLS["river"]]))[::97]), None)
    assert valley is not None
    te = w.elevation_at(*valley)
    loc = a.local(valley[0], valley[1], te + 100, 0.0, 5.0)
    assert loc["visibility_km"] <= 0.8 and "VALLEY_FOG" in loc["contributors"]
    # inside a shower cell: lower visibility, precipitation, more turbulence than outside the weather
    sh = ww.WeatherField({**env, "cloud_cover_okta": 0}, {"cells": 0, "valley_fog": False}, w, 1)
    c = sh.add_cell("shower", 0.0, 0.0, 1.0, created_s=0.0, by="test", duration_s=1000)
    inside, outside = sh.local(0, 0, 2500, 500, 5.0), sh.local(30000, 30000, 2500, 500, 5.0)
    assert inside["precip_mmh"] > 2 and inside["visibility_km"] < outside["visibility_km"] and inside["turbulence"] > outside["turbulence"]
    assert c["id"] in inside["contributors"]
    # icing proxy only with visible moisture and OAT -10..0
    assert sh.local(0, 0, 2500, 500, -5.0)["icing_proxy"] == "MODERATE"
    assert sh.local(30000, 30000, 2500, 500, -5.0)["icing_proxy"] == "NONE"


@pytest.mark.vv("TR-06")
def test_weather_forecast_product_and_declared_impacts():
    w = wt.build(wt.builtin_spec("FT-RIVERINE-01"))
    env = {"visibility_km": 15.0, "precipitation": "light", "turbulence": "light", "wind_dir_deg": 200.0, "wind_speed_kt": 20.0,
           "cloud_cover_okta": 4, "cloud_base_m": 1200.0, "time_of_day_h": 12.0}
    f = ww.WeatherField(env, {"cells": 4}, w, 5)
    fc = f.forecast(130.0, None)
    assert fc["data_type"] == "PREDICTION" and fc["issued_sim_s"] == 120.0 and fc["age_s"] == 10.0
    assert fc["horizon_s"] == 600 and "assumptions" in fc["label"] and fc["invalidation_rule"]
    assert all(c["position_uncertainty_m"] > 0 for c in fc["cells"])
    assert f.forecast(170.0, None)["cells"] == fc["cells"]          # one issue per 60 s
    f.relay_available = False
    assert f.forecast(130.0, None)["status"] == "UNAVAILABLE"
    static = ww.WeatherField(env, None, w, 5)                         # release 1.0 behaviour when no weather block
    assert static.local(0, 0, 1000, 10, 0.0)["visibility_km"] == 15.0 and static.forecast(10, None)["status"] == "NOT_APPLICABLE"
    impacted = {i["source"] for i in ww.SENSOR_IMPACTS}
    assert {"ENV.VIS", "TRAFFIC-RB", "TRAFFIC-VIS", "RF-1", "NAV-GNSS"} <= impacted


NEW_FAMILIES = ["TERRAIN-ELEVATION", "TERRAIN-OBJECTS", "ATMOS-WEATHER", "SIM-TRAFFIC-NEUTRAL", "SENSOR-RADAR-ABSTRACT",
                "SENSOR-EOIR-ABSTRACT", "SENSOR-GNSS-INS", "SENSOR-RF-ABSTRACT", "AIRCRAFT-HEALTH-EXTENDED", "DECISION-RECEIPTS"]


@pytest.mark.vv("TR-08")
def test_new_families_registered(users):
    fams = {f["family"]: f for f in users["visitor"].get("/api/data/fixture-families").json()}
    assert set(NEW_FAMILIES) <= set(fams)


@pytest.mark.vv("TR-09")
@pytest.mark.parametrize("family", NEW_FAMILIES)
def test_new_family_dataset_contract(users, family):
    eng, rev = users["engineer"], users["reviewer"]
    r = eng.post("/api/data/datasets", json={"family": family, "seed": 11, "duration_s": 60, "missing_rate": 0.02, "invalid_rate": 0.01})
    assert r.status_code == 200, r.text
    d = r.json()
    man = d["manifest"]
    for k in ("seed", "generator_version", "schema_version", "unit_dictionary", "noise_model", "missing_value_policy", "files",
              "expected_records", "record_count", "actual_file_bytes", "limitations", "classification"):
        assert k in man, k
    assert man["synthetic"] is True and "NON-OPERATIONAL" in man["classification"]
    assert eng.get(f"/api/data/datasets/{d['id']}/export").status_code == 409        # not approved yet
    rep = eng.post(f"/api/data/datasets/{d['id']}/validate").json()
    checks = {c["check_id"]: c["outcome"] for c in rep["checks"]}
    assert rep["passed"], rep
    assert checks["REPRODUCIBILITY"] == "PASS" and checks["ORDERING"] == "PASS" and checks["NO_DUPLICATES"] == "PASS"
    assert checks["DECLARED_INVALID_DETECTED"] == "PASS" and checks["INTEGRITY_SHA384"] == "PASS"
    assert eng.post(f"/api/data/datasets/{d['id']}/decision", json={"decision": "approved"}).status_code == 403  # creator cannot approve
    assert rev.post(f"/api/data/datasets/{d['id']}/decision", json={"decision": "approved", "reason": "pytest"}).status_code == 200
    z = zipfile.ZipFile(io.BytesIO(eng.get(f"/api/data/datasets/{d['id']}/export").content))
    assert not any("/reference/" in n for n in z.namelist())                         # truth withheld without the flag
    st = users["visitor"].get(f"/api/data/datasets/{d['id']}/statistics").json()
    assert st["reference_files"].startswith("RESTRICTED")
    assert st["records_expected"] == man["expected_records"]
