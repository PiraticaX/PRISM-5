"""Release 1.1 synthetic data families (TR-08): terrain, atmosphere, neutral traffic, generic sensors,
extended aircraft health and decision receipts.

Every family is written as a zstd Parquet table in which each row carries `sample_index`, `t_s`, a
primary `value` column and a `record_crc32` over the row's canonical encoding. The reader recomputes the
CRC, so a deliberately corrupted row is detected (DECLARED_INVALID_DETECTED), exactly as for the
release 1.0 binary families.

Missing samples are absent rows: there is a gap in `sample_index`, never a zero. The restricted
reference (truth) is written under `reference/`.

All content is SYNTHETIC and FICTIONAL:
- traffic is neutral civil traffic only;
- sensors are abstract;
- no real equipment performance is modelled.
"""
from __future__ import annotations

import json
import math
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

V2_FAMILIES: dict[str, dict[str, Any]] = {
    "TERRAIN-ELEVATION": {"name": "Fictional terrain elevation grid", "category": "terrain", "record_bytes": 0, "rate_hz": 0.0,
                          "format": "parquet", "unit": "m", "value_domain": "[-1000, 9000] m",
                          "noise": "none (procedural generator output, exact)", "static": True,
                          "description": "One row per grid cell of a fictional world: elevation, slope, aspect, terrain class."},
    "TERRAIN-OBJECTS": {"name": "Fictional terrain objects and routes", "category": "terrain", "record_bytes": 0, "rate_hz": 0.0,
                        "format": "parquet", "unit": "m", "value_domain": "object height [0, 400] m", "noise": "none", "static": True,
                        "description": "Settlements, buildings, structures, masts, turbines, roads, bridges, tunnels and rivers of a fictional world."},
    "ATMOS-WEATHER": {"name": "Synthetic weather probe observations", "category": "atmosphere", "record_bytes": 0, "rate_hz": 2.0 * 9,
                      "format": "parquet", "unit": "km (visibility)", "value_domain": "visibility [0.05, 100] km",
                      "noise": "visibility N(0, 0.3 km), precipitation N(0, 0.2 mm/h)",
                      "description": "9 fictional weather probes at 2 Hz sampling the deterministic weather field (cells, cloud, fog)."},
    "SIM-TRAFFIC-NEUTRAL": {"name": "Neutral civil traffic cooperative reports", "category": "traffic", "record_bytes": 0, "rate_hz": 1.0 * 6,
                            "format": "parquet", "unit": "m", "value_domain": "position within the fictional world",
                            "noise": "position N(0, 30 m) per axis; transponder dropout per declared schedule",
                            "description": "Six generic cooperative civil aircraft reporting position at 1 Hz. No identification semantics."},
    "SENSOR-RADAR-ABSTRACT": {"name": "Abstract range-bearing observations of neutral traffic", "category": "generic-sensor",
                              "record_bytes": 0, "rate_hz": 5.0 * 6, "format": "parquet", "unit": "m, deg, m/s",
                              "value_domain": "range [0, 40000] m", "noise": "range N(0, 50 m), bearing N(0, 0.5 deg), range-rate N(0, 2 m/s); x(1+0.05 precip)",
                              "description": "Generic range/bearing/range-rate of neutral traffic from the GRAM-1 track; detection probability falls with range."},
    "SENSOR-EOIR-ABSTRACT": {"name": "Abstract visual-contact reports", "category": "generic-sensor", "record_bytes": 0, "rate_hz": 2.0 * 6,
                             "format": "parquet", "unit": "contact (0/1), deg", "value_domain": "{0, 1}",
                             "noise": "bearing N(0, 1 deg) when in contact",
                             "description": "Symbolic visual contact yes/no with bearing; available within min(visibility, 10 km). No identification, no imagery."},
    "SENSOR-GNSS-INS": {"name": "Generic GNSS and inertial position estimates", "category": "navigation", "record_bytes": 0, "rate_hz": 10.0,
                        "format": "parquet", "unit": "m", "value_domain": "position within the fictional world",
                        "noise": "GNSS N(0, 4 m) horizontal, N(0, 6 m) vertical; INS random-walk drift 0.05 m/s^0.5",
                        "description": "10 Hz GNSS and INS horizontal position along a headless GRAM-1 flight, with optional declared GNSS outage."},
    "SENSOR-RF-ABSTRACT": {"name": "Abstract RF link quality", "category": "generic-sensor", "record_bytes": 0, "rate_hz": 5.0,
                           "format": "parquet", "unit": "dB, ms", "value_domain": "SNR [-10, 40] dB",
                           "noise": "SNR N(0, 0.8 dB); latency lognormal around declared base",
                           "description": "Signal presence, SNR, latency and packet loss of a generic laboratory data link. No content."},
    "AIRCRAFT-HEALTH-EXTENDED": {"name": "Extended GRAM-1 health telemetry", "category": "subsystem-health", "record_bytes": 0, "rate_hz": 10.0,
                                 "format": "parquet", "unit": "mixed (declared per column)", "value_domain": "see unit dictionary",
                                 "noise": "registered sensor sigma per channel",
                                 "description": "10 Hz engines, hydraulics, electrical, fuel, structure and thermal channels with optional declared conditions."},
    "DECISION-RECEIPTS": {"name": "Decision receipts from a headless advisory run", "category": "decision-evidence", "record_bytes": 0,
                          "rate_hz": 0.0, "format": "parquet+jsonl", "unit": "receipt", "value_domain": "receipts", "noise": "n/a",
                          "event": True,
                          "description": "Receipts produced by the real advisory engine during a deterministic headless GRAM-1 run with declared fault tests."},
}


# ====================================================================== row integrity
def _canon(v: Any) -> str:
    if v is None:
        return "~"
    if isinstance(v, (float, np.floating)):
        return "nan" if not np.isfinite(v) else f"{float(v):.9g}"
    return str(v)


def _crc_rows(cols: dict[str, list[Any]], order: list[str]) -> list[int]:
    n = len(cols[order[0]])
    return [zlib.crc32("|".join(_canon(cols[k][i]) for k in order).encode()) for i in range(n)]


def _write_table(out_dir: Path, fname: str, cols: dict[str, list[Any]], gap: set[int], bad: set[int], meta: dict[str, str],
                 rng: np.random.Generator) -> int:
    order = list(cols)
    crc = _crc_rows(cols, order)
    keep = [i for i in range(len(crc)) if i not in gap]
    out = {k: [cols[k][i] for i in keep] for k in order}
    out["record_crc32"] = [crc[i] for i in keep]
    for j, i in enumerate(keep):  # corrupt declared-invalid rows after the CRC is computed
        if i in bad:
            v = out["value"][j]
            out["value"][j] = (float(v) + 1000.0 + float(rng.uniform(1, 5))) if isinstance(v, (int, float, np.number)) and v is not None else -1.0
    tbl = pa.table(out, metadata={**meta, "crc.columns": ",".join(order), "crc.algorithm": "crc32 over '|'-joined canonical values"})
    pq.write_table(tbl, out_dir / fname, compression="zstd")
    return len(keep)


def read_v2(family: str, out_dir: Path) -> dict[str, Any]:
    fname = family.lower() + ".parquet"
    t = pq.read_table(out_dir / fname)
    order = t.schema.metadata[b"crc.columns"].decode().split(",")
    d = t.to_pydict()
    recs, rejected = [], []
    crc = _crc_rows({k: d[k] for k in order}, order)
    for i in range(t.num_rows):
        idx = d["sample_index"][i]
        if crc[i] != d["record_crc32"][i]:
            rejected.append({"sample_index": idx, "reason": "CRC_MISMATCH"})
            continue
        recs.append({"sample_index": idx, "t": d["t_s"][i], "value": d["value"][i],
                     **{k: d[k][i] for k in order if k not in ("sample_index", "t_s", "value")}})
    return {"records": recs, "rejected": rejected}


# ====================================================================== helpers
def _gap_bad(rng: np.random.Generator, n: int, missing_rate: float, invalid_rate: float) -> tuple[set[int], set[int]]:
    gap = set(np.nonzero(rng.random(n) < missing_rate)[0].tolist()) if missing_rate > 0 else set()
    bad = set(np.nonzero(rng.random(n) < invalid_rate)[0].tolist()) - gap if invalid_rate > 0 else set()
    return gap, bad


def _flight(seed: int, seconds: float, hz: float, conditions: list[dict[str, Any]] | None = None, traffic: int = 0):
    """Headless GRAM-1 truth trajectory (dt 0.1 s) sampled at hz; yields (t, model)."""
    from ..simulation.model import Condition, GenericAircraftModel
    from ..simulation.scenario_defaults import default_config
    cfg = default_config()
    cfg["traffic"] = {"count": traffic, "seed": seed + 7}
    m = GenericAircraftModel(cfg, seed)
    conds = sorted(conditions or [], key=lambda c: c["at_s"])
    every = max(1, int(round(1.0 / (hz * 0.1))))
    for i in range(int(seconds / 0.1)):
        while conds and conds[0]["at_s"] <= m.t:
            c = conds.pop(0)
            m.conditions.append(Condition(id=f"DS{i}", kind=c["kind"], intensity=float(c.get("intensity", 0.6)), start_s=m.t,
                                          duration_s=c.get("duration_s"), initiated_by="dataset-generator"))
        m.step(0.1)
        if i % every == 0:
            yield m.t, m


def _world(params: dict[str, Any]):
    from ..world import terrain as wt
    wid = params.get("world_id", "FT-HIGHLANDS-02")
    if wid not in wt.BUILTIN_WORLDS:
        raise ValueError(f"world_id must be a built-in fictional world: {sorted(wt.BUILTIN_WORLDS)}")
    return wt, wt.build(wt.builtin_spec(wid))


# ====================================================================== generators
def generate_v2(family: str, seed: int, duration_s: float, out_dir: Path, missing_rate: float, invalid_rate: float,
                params: dict[str, Any]) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    spec = V2_FAMILIES[family]
    fname = family.lower() + ".parquet"
    meta = {"family": family, "classification": "LAB-SYNTHETIC / FICTIONAL / NON-OPERATIONAL", "seed": str(seed)}
    reference: dict[str, Any] = {}
    units: dict[str, str] = {}
    limitations: list[str] = []
    cols: dict[str, list[Any]]

    if family == "TERRAIN-ELEVATION":
        wt, w = _world(params)
        lod = params.get("lod", "L1")
        if lod not in wt.LODS:
            raise ValueError("lod must be L0, L1 or L2")
        s = wt.LODS[lod]
        e, sl, asp, cl = w.elevation[::s, ::s], w.slope_deg[::s, ::s], w.aspect_deg[::s, ::s], w.classes[::s, ::s]
        g = e.shape[0]
        rr, cc = np.mgrid[0:g, 0:g]
        xs, ys = cc * w.spacing * s - wt.EXTENT_M / 2, rr * w.spacing * s - wt.EXTENT_M / 2
        n = g * g
        cols = {"sample_index": list(range(n)), "t_s": [0.0] * n, "value": e.ravel().astype(float).tolist(),
                "row": rr.ravel().tolist(), "col": cc.ravel().tolist(), "x_m": xs.ravel().tolist(), "y_m": ys.ravel().tolist(),
                "slope_deg": sl.ravel().astype(float).tolist(), "aspect_deg": asp.ravel().astype(float).tolist(),
                "terrain_class": [wt.CLASSES[int(k)] for k in cl.ravel()]}
        units = {"value": "m (elevation)", "x_m": "m", "y_m": "m", "slope_deg": "deg", "aspect_deg": "deg (downslope, 0 = north)"}
        man = wt.manifest(w.spec)
        reference = {"world_id": w.spec["world_id"], "world_sha384": man["world_sha384"], "spec": w.spec, "lod": lod}
        meta.update({"world_id": w.spec["world_id"], "lod": lod, "coordinate_system": wt.COORDINATE_SYSTEM})
        expected = n
    elif family == "TERRAIN-OBJECTS":
        wt, w = _world(params)
        feats = []
        for o in w.objects:
            feats.append(("object", o["id"], o["kind"], o["x_m"], o["y_m"], o.get("ground_m"), float(o["height_m"]), json.dumps([[o["x_m"], o["y_m"]]])))
        for i, r in enumerate(w.roads):
            feats.append(("route", f"RD-{i + 1:03d}", r["class"], r["points"][0][0], r["points"][0][1], None, 0.0, json.dumps(r["points"])))
        for r in w.rivers:
            feats.append(("hydrography", r["id"], "river", r["points"][0][0], r["points"][0][1], None, 0.0, json.dumps(r["points"])))
        for s in w.settlements:
            feats.append(("settlement", s["id"], s.get("population_class", "settlement"), s["x_m"], s["y_m"], s["elevation_m"], 0.0, "[]"))
        n = len(feats)
        cols = {"sample_index": list(range(n)), "t_s": [0.0] * n, "value": [f[6] for f in feats], "layer": [f[0] for f in feats],
                "feature_id": [f[1] for f in feats], "kind": [f[2] for f in feats], "x_m": [f[3] for f in feats], "y_m": [f[4] for f in feats],
                "ground_m": [f[5] for f in feats], "geometry_json": [f[7] for f in feats]}
        units = {"value": "m (object height above ground)", "x_m": "m", "y_m": "m", "ground_m": "m"}
        reference = {"world_id": w.spec["world_id"], "world_sha384": wt.manifest(w.spec)["world_sha384"]}
        meta.update({"world_id": w.spec["world_id"]})
        expected = n
    elif family == "ATMOS-WEATHER":
        from ..world import weather as ww
        wt, w = _world(params)
        env = {"visibility_km": 25.0, "precipitation": params.get("precipitation", "light"), "turbulence": "light", "wind_dir_deg": 250.0,
               "wind_speed_kt": 18.0, "cloud_cover_okta": int(params.get("cloud_cover_okta", 5)), "cloud_base_m": 1500.0, "time_of_day_h": 7.5}
        field = ww.WeatherField(env, {"cells": int(params.get("cells", 5)), "seed": seed}, w, seed)
        probes = [(x, y) for y in (-20000.0, 0.0, 20000.0) for x in (-20000.0, 0.0, 20000.0)]
        ticks = int(duration_s * 2)
        cols = {k: [] for k in ("sample_index", "t_s", "value", "probe_id", "x_m", "y_m", "alt_m", "precip_mmh", "turbulence", "in_cloud",
                                "icing_proxy")}
        truth = {k: [] for k in ("sample_index", "visibility_km", "precip_mmh", "contributors")}
        k = 0
        for i in range(ticks):
            t = i / 2.0
            for pid, (x, y) in enumerate(probes):
                te = w.elevation_at(x, y) or 0.0
                alt = te + 300.0
                loc = field.local(x, y, alt, t, oat_c=2.0)
                vis = max(0.05, loc["visibility_km"] + float(rng.normal(0, 0.3)))
                cols["sample_index"].append(k); cols["t_s"].append(t); cols["value"].append(vis); cols["probe_id"].append(f"WXP-{pid + 1}")
                cols["x_m"].append(x); cols["y_m"].append(y); cols["alt_m"].append(round(alt, 1))
                cols["precip_mmh"].append(max(0.0, loc["precip_mmh"] + float(rng.normal(0, 0.2))))
                cols["turbulence"].append(loc["turbulence"]); cols["in_cloud"].append(int(loc["in_cloud"])); cols["icing_proxy"].append(loc["icing_proxy"])
                truth["sample_index"].append(k); truth["visibility_km"].append(loc["visibility_km"]); truth["precip_mmh"].append(loc["precip_mmh"])
                truth["contributors"].append(",".join(loc["contributors"]))
                k += 1
        pq.write_table(pa.table(truth), out_dir / "reference" / "weather-truth.parquet", compression="zstd")
        reference = {"cells": [field.cell_state(c, 0.0) for c in field.cells], "environment": env, "weather_seed": field.seed}
        units = {"value": "km (observed visibility)", "precip_mmh": "mm/h", "turbulence": "severity index (proxy)", "alt_m": "m"}
        limitations = ["Icing is a temperature/moisture PROXY, not an accretion model.", "Probe OAT fixed at +2 degC for the icing proxy."]
        expected = k
    elif family in ("SIM-TRAFFIC-NEUTRAL", "SENSOR-RADAR-ABSTRACT", "SENSOR-EOIR-ABSTRACT"):
        hz = {"SIM-TRAFFIC-NEUTRAL": 1.0, "SENSOR-RADAR-ABSTRACT": 5.0, "SENSOR-EOIR-ABSTRACT": 2.0}[family]
        precip = float(params.get("precip_mmh", 0.0))
        vis_km = float(params.get("visibility_km", 15.0))
        cols = {k: [] for k in ("sample_index", "t_s", "value", "track_id")}
        extra: dict[str, list[Any]] = {}
        truth = {k: [] for k in ("sample_index", "track_id", "x_m", "y_m", "alt_m", "gs_ms", "hdg_deg", "range_m", "bearing_deg")}
        drop = {f"TFC-{i:02d}": (float(rng.uniform(60, max(61, duration_s - 60))), float(rng.uniform(20, 60)))
                for i in rng.choice(range(1, 7), size=int(params.get("transponder_dropouts", 1)), replace=False)} \
            if family == "SIM-TRAFFIC-NEUTRAL" else {}
        k = 0
        prev_r: dict[str, float] = {}
        for t, m in _flight(seed, duration_s, hz, traffic=6):
            ox, oy, oalt = m.s.x_m, m.s.y_m, m.s.alt_m
            for tf in m.traffic:
                dx, dy, dz = tf["x_m"] - ox, tf["y_m"] - oy, tf["alt_m"] - oalt
                rng_m = math.sqrt(dx * dx + dy * dy + dz * dz)
                brg = math.degrees(math.atan2(dx, dy)) % 360.0
                rr = (rng_m - prev_r.get(tf["id"], rng_m)) * hz
                prev_r[tf["id"]] = rng_m
                row = None
                if family == "SIM-TRAFFIC-NEUTRAL":
                    d = drop.get(tf["id"])
                    if not (d and d[0] <= t < d[0] + d[1]):
                        row = {"value": tf["x_m"] + float(rng.normal(0, 30)), "y_m": tf["y_m"] + float(rng.normal(0, 30)),
                               "alt_m": tf["alt_m"] + float(rng.normal(0, 15)), "cooperative": 1}
                elif family == "SENSOR-RADAR-ABSTRACT":
                    pd = 0.98 if rng_m < 30000 else max(0.0, 0.98 * (40000 - rng_m) / 10000)
                    if rng.random() < pd:
                        f = 1.0 + 0.05 * precip
                        row = {"value": rng_m + float(rng.normal(0, 50 * f)), "bearing_deg": (brg + float(rng.normal(0, 0.5 * f))) % 360.0,
                               "range_rate_ms": rr + float(rng.normal(0, 2 * f)), "sigma_range_m": 50 * f, "sigma_bearing_deg": 0.5 * f}
                else:
                    in_range = rng_m < min(vis_km, 10.0) * 1000.0
                    row = {"value": int(in_range), "bearing_deg": ((brg + float(rng.normal(0, 1.0))) % 360.0) if in_range else None,
                           "visibility_km": vis_km}
                if row is not None:
                    cols["sample_index"].append(k); cols["t_s"].append(round(t, 3)); cols["track_id"].append(tf["id"])
                    cols["value"].append(row.pop("value"))
                    for kk, vv in row.items():
                        extra.setdefault(kk, []).append(vv)
                truth["sample_index"].append(k); truth["track_id"].append(tf["id"])
                for kk in ("x_m", "y_m", "alt_m", "gs_ms", "hdg_deg"):
                    truth[kk].append(tf[kk])
                truth["range_m"].append(rng_m); truth["bearing_deg"].append(brg)
                k += 1
        # rows absent by design (dropout / no detection) are declared below as non-detections, not as missing data
        nondetect = sorted(set(truth["sample_index"]) - set(cols["sample_index"]))
        cols.update(extra)
        # re-index payload rows densely so declared gaps/invalid refer to payload rows
        observed_from = cols["sample_index"]
        cols["truth_index"] = observed_from
        cols["sample_index"] = list(range(len(observed_from)))
        pq.write_table(pa.table(truth), out_dir / "reference" / "traffic-truth.parquet", compression="zstd")
        reference = {"non_detected_truth_rows": len(nondetect), "transponder_dropouts": drop, "precip_mmh": precip}
        units = {"value": {"SIM-TRAFFIC-NEUTRAL": "m (reported x)", "SENSOR-RADAR-ABSTRACT": "m (range)",
                           "SENSOR-EOIR-ABSTRACT": "contact 0/1"}[family], "bearing_deg": "deg true", "range_rate_ms": "m/s"}
        limitations = ["Neutral civil traffic only; no identification, classification or intent.",
                       "Observer is a headless GRAM-1 flight with the default scenario profile."]
        expected = len(cols["sample_index"])
    elif family == "SENSOR-GNSS-INS":
        outage = params.get("gnss_outage", [120.0, 60.0])
        cols = {k: [] for k in ("sample_index", "t_s", "value", "gnss_y_m", "gnss_alt_m", "gnss_valid", "ins_x_m", "ins_y_m",
                                "sigma_gnss_h_m", "sigma_ins_h_m")}
        truth = {k: [] for k in ("sample_index", "x_m", "y_m", "alt_m")}
        dx = dy = 0.0
        k = 0
        for t, m in _flight(seed, duration_s, 10.0):
            dx += float(rng.normal(0, 0.05 * math.sqrt(0.1))) * 10
            dy += float(rng.normal(0, 0.05 * math.sqrt(0.1))) * 10
            in_out = outage and outage[0] <= t < outage[0] + outage[1]
            cols["sample_index"].append(k); cols["t_s"].append(round(t, 3))
            cols["value"].append(None if in_out else m.s.x_m + float(rng.normal(0, 4)))
            cols["gnss_y_m"].append(None if in_out else m.s.y_m + float(rng.normal(0, 4)))
            cols["gnss_alt_m"].append(None if in_out else m.s.alt_m + float(rng.normal(0, 6)))
            cols["gnss_valid"].append(0 if in_out else 1)
            cols["ins_x_m"].append(m.s.x_m + dx); cols["ins_y_m"].append(m.s.y_m + dy)
            cols["sigma_gnss_h_m"].append(None if in_out else 4.0); cols["sigma_ins_h_m"].append(round(math.hypot(dx, dy) + 1.0, 3))
            truth["sample_index"].append(k); truth["x_m"].append(m.s.x_m); truth["y_m"].append(m.s.y_m); truth["alt_m"].append(m.s.alt_m)
            k += 1
        pq.write_table(pa.table(truth), out_dir / "reference" / "position-truth.parquet", compression="zstd")
        reference = {"gnss_outage": outage, "ins_drift_model": "random walk 0.05 m/s^0.5 per axis"}
        units = {"value": "m (GNSS x)", "gnss_y_m": "m", "gnss_alt_m": "m", "ins_x_m": "m", "ins_y_m": "m"}
        limitations = ["GNSS values during the declared outage are null with gnss_valid = 0 (UNAVAILABLE), never zero."]
        expected = k
    elif family == "SENSOR-RF-ABSTRACT":
        base_lat = float(params.get("base_latency_ms", 35.0))
        fade = params.get("fade", [90.0, 40.0, 8.0])  # start s, duration s, mm/h equivalent
        n = int(duration_s * 5)
        cols = {k: [] for k in ("sample_index", "t_s", "value", "latency_ms", "packet_lost", "signal_present")}
        truth = {k: [] for k in ("sample_index", "snr_true_db", "latency_true_ms")}
        for i in range(n):
            t = i / 5.0
            pr = fade[2] if fade and fade[0] <= t < fade[0] + fade[1] else 0.0
            snr = 24.0 - 0.15 * pr
            lat = base_lat * (1.0 + 0.4 * (pr > 0))
            lost = int(rng.random() < (0.01 + 0.02 * pr))
            cols["sample_index"].append(i); cols["t_s"].append(t); cols["value"].append(snr + float(rng.normal(0, 0.8)))
            cols["latency_ms"].append(None if lost else float(lat * rng.lognormal(0, 0.15))); cols["packet_lost"].append(lost)
            cols["signal_present"].append(1)
            truth["sample_index"].append(i); truth["snr_true_db"].append(snr); truth["latency_true_ms"].append(lat)
        pq.write_table(pa.table(truth), out_dir / "reference" / "rf-truth.parquet", compression="zstd")
        reference = {"fade": fade, "base_latency_ms": base_lat}
        units = {"value": "dB (SNR)", "latency_ms": "ms"}
        limitations = ["Abstract link: no waveform, frequency, protocol or message content is modelled."]
        expected = n
    elif family == "AIRCRAFT-HEALTH-EXTENDED":
        conds = params.get("conditions") or [{"kind": "ENG2_OIL_PRESSURE_DECLINE", "at_s": 60.0, "intensity": 0.6}]
        names = ("eng1_egt_degC", "eng2_oilp_kPa", "eng1_vib_mms", "hyd_a_MPa", "hyd_b_MPa", "elec_dcv_V", "elec_gen2_A", "fuel_total_kg",
                 "struct_nz_g", "oil1_temp_degC", "thermal_bay_degC")
        sig = (3.0, 3.0, 0.15, 0.08, 0.08, 0.05, 1.5, 4.0, 0.01, 0.8, 0.5)
        cols = {k: [] for k in ("sample_index", "t_s", "value", *names[1:])}
        truth = {k: [] for k in ("sample_index", *names)}
        k = 0
        for t, m in _flight(seed, duration_s, 10.0, conditions=conds):
            e1, e2, hy, el = m.engine_truth(0), m.engine_truth(1), m.hydraulic_truth(), m.electrical_truth()
            bay = 28.0 + 6.0 * m.s.throttle + 0.02 * (e1["EGT"] - 600)
            vals = (e1["EGT"], e2["OILP"], e1["VIB"], hy["A.P"], hy["B.P"], el["DCV"], el["GEN2A"], sum(m.s.fuel_kg.values()),
                    m.s.nz_g, e1["OILT"], bay)
            cols["sample_index"].append(k); cols["t_s"].append(round(t, 3))
            cols["value"].append(vals[0] + float(rng.normal(0, sig[0])))
            for nm, v, s in zip(names[1:], vals[1:], sig[1:]):
                cols[nm].append(v + float(rng.normal(0, s)))
            truth["sample_index"].append(k)
            for nm, v in zip(names, vals):
                truth[nm].append(v)
            k += 1
        pq.write_table(pa.table(truth), out_dir / "reference" / "health-truth.parquet", compression="zstd")
        reference = {"conditions": conds, "sigma": dict(zip(names, sig))}
        units = {"value": "degC (engine 1 EGT)", **{nm: nm.rsplit("_", 1)[-1] for nm in names[1:]}}
        limitations = ["Thermal bay temperature is a fictional derived channel (throttle and EGT), not an equipment model."]
        expected = k
    elif family == "DECISION-RECEIPTS":
        cols, reference, expected = _receipts(seed, duration_s, params, out_dir)
        units = {"value": "advisory severity rank (1 info, 2 caution, 3 warning)"}
        limitations = ["Receipts come from a headless run with host-measured sources disabled, so the output is reproducible."]
    else:  # pragma: no cover
        raise ValueError(family)

    gap, bad = _gap_bad(rng, len(cols["sample_index"]), missing_rate, invalid_rate)
    written = _write_table(out_dir, fname, cols, gap, bad, meta, rng)
    (out_dir / "reference" / "reference.json").write_text(json.dumps(reference, indent=2, default=str))
    return {"files": [{"name": fname, "role": "payload", "format": "parquet (zstd)",
                       "layout": ", ".join(list(cols) + ["record_crc32"])}],
            "payload_records": written, "expected_records": expected, "unit_dictionary": units, "gap": gap, "bad": bad,
            "limitations": limitations,
            "preview": [{k: cols[k][i] for k in list(cols)[:9]} for i in range(min(12, len(cols["sample_index"]))) if i not in gap]}


def _receipts(seed: int, duration_s: float, params: dict[str, Any], out_dir: Path):
    """Run the real runtime headless (no thread, no recording) with planned fault tests and collect its receipts."""
    from ..simulation.runtime import ExperimentRuntime, RuntimeSink
    from ..simulation.scenario_defaults import default_config
    from ..simulation.sources import SOURCES

    class _Sink(RuntimeSink):
        def __init__(self):
            self.n = 0
            self.receipts: list[dict[str, Any]] = []

        def next_receipt_id(self) -> str:
            self.n += 1
            return f"DR-DS-{self.n:05d}"

        def receipt(self, rec, evidence_obs):
            self.receipts.append(rec)

    cfg = default_config()
    cfg["sources"] = {"enabled": [s.id for s in SOURCES if not s.id.startswith("CMP.")]}
    cfg["planned_faults"] = params.get("planned_faults") or [
        {"at_s": 20, "test_case_id": "FT-AVAIL-01", "target": "ADC-2.IAS", "intensity": 100, "duration_s": 20},
        {"at_s": 50, "test_case_id": "FT-CONS-01", "target": "HYD-A.P2", "intensity": 100, "duration_s": 30}]
    cfg["subsystem_conditions"] = params.get("conditions") or [{"at_s": 30, "kind": "ENG2_OIL_PRESSURE_DECLINE", "intensity": 0.8}]
    cfg["recording"] = {"enabled": False}
    sink = _Sink()
    rt = ExperimentRuntime("EXP-DATASETGEN", cfg, seed, sink, None)
    rt.state = "RUNNING"
    import time as _t
    for _ in range(int(duration_s * rt.tick_hz)):
        rt._tick(_t.perf_counter())
    order = {"info": 1, "caution": 2, "warning": 3}
    rows = sink.receipts
    with open(out_dir / "receipts.jsonl", "w") as fh:
        for r in rows:
            fh.write(json.dumps({k: v for k, v in r.items() if k != "created_at_wall"}, sort_keys=True, default=str) + "\n")
    n = len(rows)
    cols = {"sample_index": list(range(n)), "t_s": [r["sim_time_s"] for r in rows], "value": [order.get(r["severity"], 0) for r in rows],
            "receipt_id": [r["receipt_id"] for r in rows], "advisory_type": [r["advisory_type"] for r in rows],
            "title": [r["title"] for r in rows], "independent_validation": [r["independent_validation"]["result"] for r in rows],
            "evidence_count": [len(r["evidence_ids"]) for r in rows], "record_hash": [r["record_hash"] for r in rows]}
    return cols, {"planned_faults": cfg["planned_faults"], "conditions": cfg["subsystem_conditions"]}, n
