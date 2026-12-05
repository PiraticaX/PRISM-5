"""Pilot situation products computed from observations only (TR-12, TR-13, TR-21; inputs to TR-18).

- NavEstimator: GNSS/INS position estimate with an innovation gate. GNSS is *withheld* (never silently fused)
  when it disagrees with the INS prediction; the estimate then coasts on INS with growing, declared uncertainty.
- terrain_awareness(): terrain-database lookup at the estimated position (conservative: the maximum within 3 sigma),
  safe-clearance envelope, radio-altimeter cross-check, and a 60 s projection along the observed track.
  The projection is labelled PREDICTION, with an uncertainty band and an invalidation rule.
- TrafficSensing: abstract sensing of *neutral civil traffic*. Inputs are cooperative position reports, abstract
  range-bearing detections and visual-contact reports. A conservative nearest-neighbour tracker and a
  closest-point-of-approach estimate are built on them.

Nothing here reads reference truth, except the physical sensor geometry used to *generate* the sensor
measurements (the sensor sees the world). Every output is derived from those measurements and from the
navigation estimate.
"""
from __future__ import annotations

import collections
import math
from typing import Any

import numpy as np

KT = 0.514444
FT = 0.3048
INS_DRIFT_BOUND = 1.0          # m/sqrt(s), conservative bound used by the estimator (generator drift is 0.8)
GNSS_SIGMA = 4.0
INS_SIGMA = 1.0               # declared white noise per INS reading (m)
GATE_K = 4.0                   # innovation gate in standard deviations
USABLE = ("VALID", "DEGRADED")


def _ok(rt, sid: str, max_age: float = 1.0) -> dict[str, Any] | None:
    lv = rt.latest.get(sid)
    if lv is None or rt.status.get(sid) not in USABLE or rt.model.t - lv["measurement_time"] > max_age:
        return None
    return lv


def _ins_at(rt, sid: str, t: float) -> float | None:
    """INS sample recorded at (within 10 ms of) time t, from the accepted-observation history."""
    for ht, v, st in reversed(rt.history.get(sid, ())):
        if abs(ht - t) <= 0.01:
            return v
        if ht < t - 0.01:
            break
    return None


class NavEstimator:
    def __init__(self):
        self.fix: dict[str, Any] | None = None   # {x, y, sigma, t, ins_x, ins_y}
        self.est: dict[str, Any] = {"mode": "UNAVAILABLE", "data_type": "UNAVAILABLE", "reason": "no position fix yet"}
        self.hist: collections.deque = collections.deque(maxlen=40)
        self.withheld_since: float | None = None
        self.last_gnss_t: float | None = None

    def update(self, rt) -> dict[str, Any]:
        t = rt.model.t
        gx, gy = _ok(rt, "NAV-GNSS.X"), _ok(rt, "NAV-GNSS.Y")
        ix, iy = _ok(rt, "NAV-INS.X", 0.5), _ok(rt, "NAV-INS.Y", 0.5)
        gnss = (gx["value"], gy["value"]) if gx and gy else None
        ins = (ix["value"], iy["value"]) if ix and iy else None
        if gnss is not None and ins is not None:
            # time alignment: carry the GNSS fix (measured at tg) forward to the INS time with the INS delta since tg
            hx, hy = _ins_at(rt, "NAV-INS.X", gx["measurement_time"]), _ins_at(rt, "NAV-INS.Y", gy["measurement_time"])
            if hx is not None and hy is not None:
                gnss = (gnss[0] + ins[0] - hx, gnss[1] + ins[1] - hy)
        innov = gate = None
        reason = None
        mode = "UNAVAILABLE"
        if self.fix is not None and ins is not None:
            dt = max(0.0, t - self.fix["t"])
            px = self.fix["x"] + ins[0] - self.fix["ins_x"]
            py = self.fix["y"] + ins[1] - self.fix["ins_y"]
            ps = math.sqrt(self.fix["sigma"] ** 2 + INS_DRIFT_BOUND ** 2 * dt + 2.0 * INS_SIGMA ** 2)  # two INS readings in the delta
            fresh = gnss is not None and gx["measurement_time"] != self.last_gnss_t
            if gnss is not None and not fresh:
                # this GNSS fix was already used: propagate on INS until the next fix, keeping the last decision
                prev = self.est.get("mode")
                mode = prev if prev in ("GNSS+INS", "INS_ONLY (GNSS WITHHELD)") else "GNSS+INS"
                reason = self.est.get("reason") if mode != "GNSS+INS" else None
                innov, gate = self.est.get("innovation_m"), self.est.get("gate_m")
            elif gnss is not None:
                self.last_gnss_t = gx["measurement_time"]
                innov = math.hypot(gnss[0] - px, gnss[1] - py)
                gate = GATE_K * math.sqrt(GNSS_SIGMA ** 2 + ps ** 2) * math.sqrt(2)
                if innov <= gate:
                    w = ps ** 2 / (ps ** 2 + GNSS_SIGMA ** 2)
                    fx, fy = px + w * (gnss[0] - px), py + w * (gnss[1] - py)
                    fs = math.sqrt(1.0 / (1.0 / ps ** 2 + 1.0 / GNSS_SIGMA ** 2))
                    self.fix = {"x": fx, "y": fy, "sigma": fs, "t": t, "ins_x": ins[0], "ins_y": ins[1]}
                    mode, self.withheld_since = "GNSS+INS", None
                else:
                    reason = (f"GNSS withheld: innovation {innov:.0f} m exceeds gate {gate:.0f} m "
                              f"({GATE_K:.0f} sigma); position coasts on INS")
                    self.withheld_since = self.withheld_since or t
                    mode = "INS_ONLY (GNSS WITHHELD)"
            else:
                mode = "INS_ONLY"
                reason = "GNSS not available; position coasts on INS with growing uncertainty"
            if mode != "GNSS+INS" or not fresh:
                x, y, sig = px, py, ps
            else:
                x, y, sig = self.fix["x"], self.fix["y"], self.fix["sigma"]
        elif gnss is not None and ins is not None:
            self.fix = {"x": gnss[0], "y": gnss[1], "sigma": GNSS_SIGMA, "t": t, "ins_x": ins[0], "ins_y": ins[1]}
            x, y, sig, mode = gnss[0], gnss[1], GNSS_SIGMA, "GNSS+INS"
        elif gnss is not None:
            x, y, sig, mode = gnss[0], gnss[1], GNSS_SIGMA, "GNSS_ONLY"
            reason = "INS not available; no integrity cross-check on GNSS"
        else:
            self.est = {"mode": "UNAVAILABLE", "data_type": "UNAVAILABLE", "x_m": None, "y_m": None, "sigma_m": None,
                        "reason": "no usable GNSS or INS position"}
            return self.est
        self.hist.append((t, x, y))
        gs = trk = None
        old = [h for h in self.hist if t - h[0] >= 1.9]
        if old:
            t0, x0, y0 = old[-1]
            if t - t0 > 0:
                gs = math.hypot(x - x0, y - y0) / (t - t0)
                trk = math.degrees(math.atan2(x - x0, y - y0)) % 360.0
        self.est = {"x_m": round(x, 1), "y_m": round(y, 1), "sigma_m": round(sig, 1), "mode": mode, "data_type": "ESTIMATE",
                    "gnss_status": rt.status.get("NAV-GNSS.X", "UNKNOWN"), "ins_status": rt.status.get("NAV-INS.X", "UNKNOWN"),
                    "innovation_m": None if innov is None else round(innov, 1), "gate_m": None if gate is None else round(gate, 1),
                    "time_since_fix_s": None if self.fix is None else round(t - self.fix["t"], 1),
                    "withheld_since_s": self.withheld_since, "reason": reason,
                    "ground_speed_kt": None if gs is None else round(gs / KT, 1), "track_deg": None if trk is None else round(trk, 1),
                    "basis": "GNSS/INS inverse-variance update with a 4-sigma innovation gate; INS drift bound 1.0 m/sqrt(s)"}
        return self.est


def _disc_max(world, x: float, y: float, radius: float) -> float | None:
    pts = [(x, y)] + [(x + radius * math.sin(a), y + radius * math.cos(a)) for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)]
    vals = [world.elevation_at(px, py) for px, py in pts]
    vals = [v for v in vals if v is not None]
    return max(max(vals), 0.0) if vals else None


def terrain_awareness(rt, nav: dict[str, Any], ins: dict[str, Any]) -> dict[str, Any]:
    w = rt.world
    base = {"world_id": w.spec["world_id"] if w else None, "notice": "FICTIONAL PROCEDURAL TERRAIN"}
    if w is None:
        return {**base, "status": "UNAVAILABLE", "data_type": "UNAVAILABLE", "reason": "scenario has no fictional terrain world"}
    if nav.get("x_m") is None:
        return {**base, "status": "UNAVAILABLE", "data_type": "UNAVAILABLE", "reason": "position estimate unavailable"}
    x, y, sig = nav["x_m"], nav["y_m"], max(nav["sigma_m"] or 0.0, 1.0)
    tile = w.tile_of(x, y)
    if tile is None:
        return {**base, "status": "UNAVAILABLE", "data_type": "UNAVAILABLE", "reason": "estimated position outside the fictional world"}
    if tile in rt.model.lab["tiles_unavailable"]:
        return {**base, "status": "UNAVAILABLE", "data_type": "UNAVAILABLE", "tile_id": tile,
                "reason": f"terrain database tile {tile} unavailable (laboratory condition); no terrain clearance computed"}
    alt = ins.get("ALT") or {}
    if alt.get("value") is None:
        return {**base, "status": "UNAVAILABLE", "data_type": "UNAVAILABLE", "tile_id": tile, "reason": "altitude unavailable"}
    alt_m = alt["value"] * FT
    r3 = min(3.0 * sig, 3000.0)
    t_center = w.elevation_at(x, y)
    t_cons = _disc_max(w, x, y, r3)
    msa = max(filter(None, [w.clearance_at(px, py) for px, py in [(x, y), (x + r3, y), (x - r3, y), (x, y + r3), (x, y - r3)]]))
    hat = alt_m - t_cons
    ralt = rt._single("RALT") if "RALT" in rt.sources else {"validity": "UNKNOWN", "value": None}
    cross = {"status": "NOT_APPLICABLE", "reason": ralt.get("reason") or "radio altimeter not valid"}
    if ralt.get("value") is not None and ralt.get("validity") in USABLE:
        spread = (t_cons - min(t_center, t_cons)) if t_center is not None else 0.0
        tol = 40.0 + spread
        diff = ralt["value"] * FT - (alt_m - max(t_center or 0.0, 0.0))
        cross = {"status": "AGREE" if abs(diff) <= tol else "DISAGREE", "difference_m": round(diff, 1), "tolerance_m": round(tol, 1),
                 "basis": "radio height vs barometric altitude minus terrain-database elevation"}
    proj = None
    hdg, vs = ins.get("HDG") or {}, ins.get("VS") or {}
    gs_kt = nav.get("ground_speed_kt")
    trk = nav.get("track_deg") if nav.get("track_deg") is not None else hdg.get("value")
    if gs_kt is not None and trk is not None and vs.get("value") is not None:
        gs = gs_kt * KT
        vs_ms = vs["value"] * FT / 60.0
        pts = []
        for k in range(1, 13):
            dt = 5.0 * k
            px, py = x + gs * dt * math.sin(math.radians(trk)), y + gs * dt * math.cos(math.radians(trk))
            ps = math.sqrt(sig ** 2 + (0.02 * gs * dt) ** 2)
            te = _disc_max(w, px, py, min(3 * ps, 3000.0))
            a = alt_m + vs_ms * dt
            band = 3.0 * math.sqrt(2.4 ** 2 + (0.18 * dt) ** 2)
            pts.append({"t_s": dt, "x_m": round(px, 0), "y_m": round(py, 0), "altitude_m": round(a, 1),
                        "terrain_m": None if te is None else round(te, 1),
                        "clearance_m": None if te is None else round(a - te, 1), "band_m": round(band, 1)})
        valid = [p for p in pts if p["clearance_m"] is not None]
        mn = min(valid, key=lambda p: p["clearance_m"]) if valid else None
        proj = {"horizon_s": 60, "points": pts, "min_clearance_m": mn["clearance_m"] if mn else None,
                "min_at_s": mn["t_s"] if mn else None, "band_m": mn["band_m"] if mn else None, "data_type": "PREDICTION",
                "label": "projected under stated assumptions: constant track, ground speed and vertical speed",
                "invalidation_rule": "void if track changes > 5 deg, vertical speed changes > 500 ft/min, or position sigma > 100 m",
                "uncertainty": "terrain taken as the maximum within 3 sigma of each projected position; altitude band 3 sigma"}
    lowest = min([hat] + ([proj["min_clearance_m"]] if proj and proj["min_clearance_m"] is not None else []))
    assessment = "CLEAR" if lowest >= 300 else ("REVIEW" if lowest >= 150 else "CAUTION")
    return {**base, "status": "AVAILABLE", "tile_id": tile, "data_type": "DERIVED",
            "terrain_elevation_m": None if t_center is None else round(t_center, 1), "terrain_conservative_m": round(t_cons, 1),
            "search_radius_m": round(r3, 0), "altitude_m": round(alt_m, 1), "altitude_validity": alt.get("validity"),
            "height_above_terrain_m": round(hat, 1), "safe_clearance_m": round(msa, 1), "below_safe_clearance": alt_m < msa,
            "radio_altitude": ralt, "cross_check": cross, "projection": proj, "assessment": assessment,
            "assessment_basis": "lowest of current and projected clearance: >= 300 m CLEAR, 150-300 m REVIEW, < 150 m CAUTION",
            "terrain_class": w.class_at(x, y)}


class TrafficSensing:
    """Abstract sensing and tracking of neutral civil traffic (no identification, intent or classification)."""
    RB_SIGMA_R, RB_SIGMA_B, COOP_SIGMA = 50.0, 0.5, 30.0

    def __init__(self, seed: int):
        self.rng = np.random.default_rng(seed + 4242)
        self.tracks: dict[str, dict[str, Any]] = {}
        self.nc = 0
        self.counts = collections.Counter()
        self.lost: list[str] = []

    def _update_track(self, tr: dict[str, Any], x: float, y: float, sigma: float, t: float, src: str, alt: float | None) -> None:
        dt = max(1e-3, t - tr["t"])
        px, py = tr["x"] + tr["vx"] * dt, tr["y"] + tr["vy"] * dt
        a, b = 0.5, 0.2
        rx, ry = x - px, y - py
        tr["x"], tr["y"] = px + a * rx, py + a * ry
        tr["vx"] += b * rx / dt
        tr["vy"] += b * ry / dt
        tr["sigma"] = max(10.0, 0.7 * sigma + 0.3 * tr["sigma"])
        tr["t"] = t
        tr["n"] += 1
        tr["src_t"][src] = t
        if alt is not None:
            tr["alt"] = alt

    def step(self, rt, nav: dict[str, Any], local_wx: dict[str, Any] | None) -> list[dict[str, Any]]:
        """Generate this tick's sensor observations, update tracks; returns the observation records."""
        m = rt.model
        t = m.t
        obs: list[dict[str, Any]] = []
        tick = rt.tick_count
        own = m.s
        nx, ny = nav.get("x_m"), nav.get("y_m")
        nsig = nav.get("sigma_m") or 0.0
        pr = (local_wx or {}).get("precip_mmh", 0.0) or 0.0
        vis_km = (local_wx or {}).get("visibility_km") or float(m.env.get("visibility_km", 20.0))
        in_cloud = bool((local_wx or {}).get("in_cloud"))
        f = 1.0 + 0.05 * pr                                    # declared rain impact on range-bearing noise
        for tf in m.traffic:
            dx, dy, dz = tf["x_m"] - own.x_m, tf["y_m"] - own.y_m, tf["alt_m"] - own.alt_m
            rng_h = math.hypot(dx, dy)
            brg = math.degrees(math.atan2(dx, dy)) % 360.0
            if tick % 10 == 0 and tf["id"] not in m.lab["transponder_off"]:        # cooperative report, 1 Hz
                obs.append({"source": "TRAFFIC-COOP", "t": round(t, 3), "reported_id": tf["id"],
                            "x_m": tf["x_m"] + float(self.rng.normal(0, self.COOP_SIGMA)),
                            "y_m": tf["y_m"] + float(self.rng.normal(0, self.COOP_SIGMA)),
                            "alt_m": tf["alt_m"] + float(self.rng.normal(0, 15.0)), "sigma_m": self.COOP_SIGMA, "_truth": tf["id"]})
            if tick % 2 == 0:                                                       # range-bearing, 5 Hz
                pd = 0.98 if rng_h < 30000 else max(0.0, 0.98 * (40000 - rng_h) / 10000)
                if self.rng.random() < pd:
                    obs.append({"source": "TRAFFIC-RB", "t": round(t, 3),
                                "range_m": rng_h + float(self.rng.normal(0, self.RB_SIGMA_R * f)),
                                "bearing_deg": (brg + float(self.rng.normal(0, self.RB_SIGMA_B * f))) % 360.0,
                                "sigma_range_m": round(self.RB_SIGMA_R * f, 2), "sigma_bearing_deg": round(self.RB_SIGMA_B * f, 3),
                                "_truth": tf["id"]})
            if tick % 5 == 0 and not in_cloud and rng_h < min(vis_km, 10.0) * 1000.0:   # visual contact, 2 Hz
                obs.append({"source": "TRAFFIC-VIS", "t": round(t, 3), "contact": True,
                            "bearing_deg": (brg + float(self.rng.normal(0, 1.0))) % 360.0, "_truth": tf["id"]})
        if nx is None:
            for o in obs:
                self.counts[o["source"]] += 1
            return obs
        # ---- tracking (observations only)
        for o in obs:
            self.counts[o["source"]] += 1
            if o["source"] == "TRAFFIC-COOP":
                tid = o["reported_id"]
                tr = self.tracks.get(tid)
                if tr is None:
                    self.tracks[tid] = {"id": tid, "x": o["x_m"], "y": o["y_m"], "vx": 0.0, "vy": 0.0, "alt": o["alt_m"], "sigma": o["sigma_m"],
                                        "t": t, "n": 1, "cooperative": True, "src_t": {"TRAFFIC-COOP": t}, "visual_t": None}
                else:
                    tr["cooperative"] = True
                    self._update_track(tr, o["x_m"], o["y_m"], o["sigma_m"], t, "TRAFFIC-COOP", o["alt_m"])
        rb = [o for o in obs if o["source"] == "TRAFFIC-RB"]
        claimed: set[str] = set()
        for o in rb:
            b = math.radians(o["bearing_deg"])
            x, y = nx + o["range_m"] * math.sin(b), ny + o["range_m"] * math.cos(b)
            sig = math.sqrt(o["sigma_range_m"] ** 2 + (o["range_m"] * math.radians(o["sigma_bearing_deg"])) ** 2 + nsig ** 2)
            best, bd = None, None
            for tr in self.tracks.values():
                if tr["id"] in claimed:
                    continue
                dt = t - tr["t"]
                px, py = tr["x"] + tr["vx"] * dt, tr["y"] + tr["vy"] * dt
                d = math.hypot(x - px, y - py)
                g = max(300.0, 3.0 * math.sqrt(sig ** 2 + tr["sigma"] ** 2) + 40.0 * dt)
                if d <= g and (bd is None or d < bd):
                    best, bd = tr, d
            if best is None:
                self.nc += 1
                tid = f"NC-{self.nc:03d}"
                self.tracks[tid] = {"id": tid, "x": x, "y": y, "vx": 0.0, "vy": 0.0, "alt": None, "sigma": sig, "t": t, "n": 1,
                                    "cooperative": False, "src_t": {"TRAFFIC-RB": t}, "visual_t": None}
                claimed.add(tid)
            else:
                claimed.add(best["id"])
                if best["cooperative"] and t - best["src_t"].get("TRAFFIC-COOP", -99) < 2.5:
                    best["src_t"]["TRAFFIC-RB"] = t              # confirmation only; cooperative report drives position
                else:
                    self._update_track(best, x, y, sig, t, "TRAFFIC-RB", None)
        for o in obs:
            if o["source"] != "TRAFFIC-VIS":
                continue
            for tr in self.tracks.values():
                brg = math.degrees(math.atan2(tr["x"] - nx, tr["y"] - ny)) % 360.0
                if abs(((brg - o["bearing_deg"] + 180) % 360) - 180) < 3.0:
                    tr["visual_t"] = t
        for tid in list(self.tracks):
            if t - self.tracks[tid]["t"] > 15.0:
                self.lost.append(tid)
                del self.tracks[tid]
        return obs

    def products(self, rt, nav: dict[str, Any]) -> list[dict[str, Any]]:
        t = rt.model.t
        nx, ny = nav.get("x_m"), nav.get("y_m")
        alt_obs = rt._instrument("ALT") if "ADC-1.ALT" in rt.sources else {}
        own_alt = alt_obs.get("value") * FT if alt_obs.get("value") is not None else None
        gs, trk = nav.get("ground_speed_kt"), nav.get("track_deg")
        ovx = ovy = None
        if gs is not None and trk is not None:
            ovx, ovy = gs * KT * math.sin(math.radians(trk)), gs * KT * math.cos(math.radians(trk))
        out = []
        for tr in self.tracks.values():
            age = t - tr["t"]
            srcs = sorted(s for s, st in tr["src_t"].items() if t - st < 3.0)
            status = "STALE" if age > 5.0 else ("TENTATIVE" if (not tr["cooperative"] and tr["n"] < 3) else
                                                ("VALID" if len(srcs) >= 2 else "DEGRADED"))
            coop = t - tr["src_t"].get("TRAFFIC-COOP", -99.0) < 3.0      # altitude comes only from recent cooperative reports
            d = {"track_id": tr["id"], "cooperative": coop, "x_m": round(tr["x"], 0), "y_m": round(tr["y"], 0),
                 "alt_m": None if (tr["alt"] is None or not coop) else round(tr["alt"], 0), "sigma_m": round(tr["sigma"], 0),
                 "ground_speed_kt": round(math.hypot(tr["vx"], tr["vy"]) / KT, 0),
                 "track_deg": round(math.degrees(math.atan2(tr["vx"], tr["vy"])) % 360.0, 0), "age_s": round(age, 1), "status": status,
                 "sources": srcs, "visual_contact": tr["visual_t"] is not None and t - tr["visual_t"] < 3.0,
                 "classification": "NEUTRAL CIVIL (synthetic)", "data_type": "DERIVED"}
            if nx is not None:
                rx, ry = tr["x"] - nx, tr["y"] - ny
                d["range_m"] = round(math.hypot(rx, ry), 0)
                d["bearing_deg"] = round(math.degrees(math.atan2(rx, ry)) % 360.0, 0)
                d["rel_alt_m"] = None if (d["alt_m"] is None or own_alt is None) else round(d["alt_m"] - own_alt, 0)
                if ovx is not None:
                    vx, vy = tr["vx"] - ovx, tr["vy"] - ovy
                    vv = vx * vx + vy * vy
                    tc = -(rx * vx + ry * vy) / vv if vv > 1e-6 else 0.0
                    tc = max(0.0, min(tc, 120.0))
                    dc = math.hypot(rx + vx * tc, ry + vy * tc)
                    d["cpa"] = {"t_s": round(tc, 0), "distance_m": round(dc, 0), "uncertainty_m": round(3 * d["sigma_m"] + 0.05 * dc, 0),
                                "horizon_s": 120, "data_type": "PREDICTION",
                                "label": "projected under constant-velocity assumption for both aircraft"}
            out.append(d)
        return sorted(out, key=lambda d: d.get("range_m") or 1e9)
