"""Deterministic, bounded weather and atmosphere generator (TR-05..TR-07).

Weather has three parts:
- a seeded set of weather cells (rain showers, stratiform rain, fog banks, haze layers);
- a moving cloud-cover field;
- terrain-coupled local effects: valley fog, orographic cloud over ridges, mechanical turbulence near terrain.

Each cell has a lifecycle (grow, mature, decay). Cells drift with the configured wind plus a small seeded
perturbation and wrap within the fictional world, so the weather stays bounded.

The same configuration and seed always produce the same weather at the same simulation time.

Products and who sees them:
- the *reference* field (configuration, cells, local truth at a point) is controller-only;
- the pilot sees ENV.* sensor observations;
- the pilot also sees a *forecast product* from the fictional weather relay FT-WX-RELAY-01, which is issued
  every 60 s with stated position uncertainty and a validity horizon.

Proxies are labelled as proxies. The icing indicator is a temperature/moisture proxy and NOT an
icing-accretion model. The sun elevation is a time-of-day proxy, because the world has no latitude.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from . import terrain as wt

GENERATOR_VERSION = "1.0.0"
CELL_KINDS = {
    "shower": {"label": "Rain shower cell", "radius_m": (2500, 6000), "precip_mmh": (4, 18), "vis_km": (2.0, 5.0), "turb": 0.6, "top_m": (5000, 9000)},
    "stratiform": {"label": "Stratiform rain area", "radius_m": (8000, 15000), "precip_mmh": (1, 4), "vis_km": (5.0, 9.0), "turb": 0.1, "top_m": (3500, 6000)},
    "fog_bank": {"label": "Fog bank", "radius_m": (4000, 9000), "precip_mmh": (0, 0), "vis_km": (0.3, 0.9), "turb": 0.0, "top_m": (150, 450)},
    "haze": {"label": "Haze layer", "radius_m": (10000, 20000), "precip_mmh": (0, 0), "vis_km": (3.0, 6.0), "turb": 0.0, "top_m": (1200, 2500)},
}
TURB = {"none": 0.0, "light": 0.35, "moderate": 0.8, "severe": 1.5}
PRECIP = {"none": 0.0, "light": 1.5, "moderate": 6.0, "heavy": 20.0}
FORECAST_PERIOD_S = 60.0
FORECAST_HORIZON_S = 600.0

# Declared sensor impacts (published in the API and documentation; also the basis of the validation tests).
SENSOR_IMPACTS = [
    {"source": "ENV.VIS", "impact": "observes local visibility at the aircraft (cells, valley fog, in-cloud)", "kind": "measured quantity"},
    {"source": "ENV.PRECIP", "impact": "observes local precipitation rate at the aircraft", "kind": "measured quantity"},
    {"source": "TRAFFIC-RB", "impact": "range and bearing noise sigma multiplied by (1 + 0.05 x local precipitation mm/h)", "kind": "noise increase"},
    {"source": "TRAFFIC-VIS", "impact": "visual contact possible only within min(local visibility, 10 km) and not in cloud", "kind": "availability"},
    {"source": "RF-1", "impact": "link SNR reduced by 0.15 dB per mm/h of local precipitation (abstract rain fade)", "kind": "signal degradation"},
    {"source": "NAV-GNSS", "impact": "none (weather does not affect the abstract GNSS model)", "kind": "none"},
    {"source": "ADC-*", "impact": "none in this release (icing proxy does not alter air data; see KL-27)", "kind": "none"},
]


def _wrap(v: float) -> float:
    half = wt.EXTENT_M / 2
    return (v + half) % wt.EXTENT_M - half


class WeatherField:
    def __init__(self, env: dict[str, Any], weather_cfg: dict[str, Any] | None, world: wt.World | None, seed: int):
        self.env = env
        self.cfg = dict(weather_cfg or {})
        self.enabled = weather_cfg is not None
        self.world = world
        self.seed = int(self.cfg.get("seed", seed + 31))
        self.rng = np.random.default_rng(self.seed)
        self.cells: list[dict[str, Any]] = []
        n = int(self.cfg.get("cells", 0)) if self.enabled else 0
        kinds = list(self.cfg.get("kinds") or ["shower", "stratiform", "fog_bank", "haze"])
        for i in range(max(0, min(n, 12))):
            self.add_cell(kinds[i % len(kinds)], None, None, None, created_s=0.0, by="scenario")
        # cloud cover noise field (moves with wind)
        cr = np.random.default_rng(self.seed + 5)
        self._cover = wt._fbm(cr, 65, 4, 3)
        self.valley_fog = bool(self.cfg.get("valley_fog", True)) and self.enabled
        self.orographic = bool(self.cfg.get("orographic", True)) and self.enabled
        self.relay_available = True

    # ------------------------------------------------------------------ cells
    def add_cell(self, kind: str, x: float | None, y: float | None, intensity: float | None, created_s: float, by: str,
                 duration_s: float | None = None) -> dict[str, Any]:
        if kind not in CELL_KINDS:
            raise ValueError(f"unknown weather cell kind {kind}")
        k = CELL_KINDS[kind]
        r = self.rng
        wind_dir = math.radians(float(self.env.get("wind_dir_deg", 270.0)))
        wind_ms = float(self.env.get("wind_speed_kt", 10.0)) * 0.514444
        # wind_dir is the direction the wind blows FROM; cells drift downwind
        vx, vy = -wind_ms * math.sin(wind_dir), -wind_ms * math.cos(wind_dir)
        cell = {"id": f"WXC-{len(self.cells) + 1:02d}", "kind": kind, "label": k["label"],
                "x0_m": float(r.uniform(-30000, 30000)) if x is None else float(x),
                "y0_m": float(r.uniform(-30000, 30000)) if y is None else float(y),
                "radius_m": float(r.uniform(*k["radius_m"])), "peak": float(r.uniform(0.6, 1.0)) if intensity is None else float(intensity),
                "vx_ms": vx * 0.8 + float(r.normal(0, 1.5)), "vy_ms": vy * 0.8 + float(r.normal(0, 1.5)),
                "top_m": float(r.uniform(*k["top_m"])), "born_s": float(created_s),
                "life_s": float(duration_s) if duration_s else float(r.uniform(900, 2400)), "precip_peak": float(r.uniform(*k["precip_mmh"])),
                "vis_min_km": float(r.uniform(*k["vis_km"])), "turb": k["turb"], "created_by": by}
        self.cells.append(cell)
        return cell

    def cell_state(self, c: dict[str, Any], t: float) -> dict[str, Any]:
        age = t - c["born_s"]
        if age < 0 or age > c["life_s"]:
            inten = 0.0
        else:
            ph = age / c["life_s"]
            inten = c["peak"] * (min(1.0, ph / 0.2) if ph < 0.2 else (1.0 if ph < 0.7 else max(0.0, (1.0 - ph) / 0.3)))
        return {"id": c["id"], "kind": c["kind"], "label": c["label"], "x_m": round(_wrap(c["x0_m"] + c["vx_ms"] * t), 1),
                "y_m": round(_wrap(c["y0_m"] + c["vy_ms"] * t), 1), "radius_m": round(c["radius_m"], 0), "intensity": round(inten, 3),
                "top_m": round(c["top_m"], 0), "motion": {"vx_ms": round(c["vx_ms"], 2), "vy_ms": round(c["vy_ms"], 2)},
                "created_by": c["created_by"]}

    def active_cells(self, t: float) -> list[dict[str, Any]]:
        return [s for s in (self.cell_state(c, t) for c in self.cells) if s["intensity"] > 0.01]

    # ------------------------------------------------------------------ local evaluation
    def _cover_at(self, x: float, y: float, t: float) -> float:
        wind_dir = math.radians(float(self.env.get("wind_dir_deg", 270.0)))
        wind_ms = float(self.env.get("wind_speed_kt", 10.0)) * 0.514444
        xs, ys = x + wind_ms * math.sin(wind_dir) * t, y + wind_ms * math.cos(wind_dir) * t
        g = self._cover.shape[0]
        c = ((xs / wt.EXTENT_M + 0.5) % 1.0) * (g - 1)
        r = ((ys / wt.EXTENT_M + 0.5) % 1.0) * (g - 1)
        return float(self._cover[int(r), int(c)])

    def local(self, x: float, y: float, alt_m: float, t: float, oat_c: float | None = None) -> dict[str, Any]:
        base_vis = float(self.env.get("visibility_km", 20.0))
        base_pr = PRECIP.get(str(self.env.get("precipitation", "none")), 0.0)
        base_turb = TURB.get(str(self.env.get("turbulence", "light")), 0.35)
        vis, pr, turb = base_vis, base_pr, base_turb
        contributors: list[str] = []
        if not self.enabled:
            return {"visibility_km": vis, "precip_mmh": pr, "turbulence": turb, "in_cloud": False, "cloud_base_m": self.env.get("cloud_base_m"),
                    "icing_proxy": "NOT_EVALUATED", "terrain_m": None, "contributors": [], "model": "static (no weather block)"}
        terrain_m = self.world.elevation_at(x, y) if self.world else None
        cls = self.world.class_at(x, y) if self.world else None
        for c in self.cells:
            s = self.cell_state(c, t)
            if s["intensity"] <= 0.01:
                continue
            d = math.hypot(_wrap(x - s["x_m"]), _wrap(y - s["y_m"]))
            if d > s["radius_m"] or alt_m > s["top_m"] + 200:
                continue
            w = s["intensity"] * (1.0 - (d / s["radius_m"]) ** 2)
            if c["kind"] == "fog_bank" and terrain_m is not None and alt_m > terrain_m + c["top_m"]:
                continue
            vis = min(vis, base_vis - (base_vis - c["vis_min_km"]) * w)
            pr += c["precip_peak"] * w
            turb += c["turb"] * w
            contributors.append(c["id"])
        cover = int(self.env.get("cloud_cover_okta", 0))
        cbase = float(self.env.get("cloud_base_m", 1800.0))
        in_cloud = cover > 0 and cbase <= alt_m <= cbase + 900.0 and self._cover_at(x, y, t) < cover / 8.0
        tod = float(self.env.get("time_of_day_h", 12.0))
        wind_kt = float(self.env.get("wind_speed_kt", 10.0))
        if self.valley_fog and terrain_m is not None and cls in ("valley", "river", "lake") and (4.0 <= tod <= 9.5) and wind_kt < 12 \
                and alt_m < terrain_m + 250:
            vis = min(vis, 0.8)
            contributors.append("VALLEY_FOG")
        if self.orographic and terrain_m is not None and cover >= 3 and cls in ("ridge", "mountain", "barren") \
                and alt_m < terrain_m + 900 and alt_m >= cbase - 300:
            in_cloud = True
            contributors.append("OROGRAPHIC_CLOUD")
        if in_cloud:
            vis = min(vis, 0.2)
        if terrain_m is not None and alt_m < terrain_m + 600 and self.world is not None:
            r, c = self.world.rc(x, y)
            slope = float(self.world.slope_deg[min(int(r), self.world.n - 1), min(int(c), self.world.n - 1)])
            mech = min(0.6, wind_kt / 40.0 * slope / 20.0)
            if mech > 0.05:
                turb += mech
                contributors.append("MECHANICAL_TURBULENCE")
        icing = "NOT_EVALUATED"
        if oat_c is not None:
            moist = in_cloud or pr > 0.5
            icing = "MODERATE" if moist and -10.0 <= oat_c <= 0.0 else ("LOW" if moist and -15.0 <= oat_c <= 2.0 else "NONE")
        return {"visibility_km": round(max(0.05, vis), 3), "precip_mmh": round(pr, 3), "turbulence": round(turb, 3), "in_cloud": in_cloud,
                "cloud_base_m": cbase, "icing_proxy": icing, "terrain_m": None if terrain_m is None else round(terrain_m, 1),
                "contributors": contributors, "model": f"weather-field {GENERATOR_VERSION}"}

    def sun_elevation_proxy_deg(self) -> float:
        tod = float(self.env.get("time_of_day_h", 12.0))
        return round(max(-12.0, 75.0 * math.sin(math.pi * (tod - 6.0) / 12.0)), 1)

    # ------------------------------------------------------------------ products
    def reference(self, t: float) -> dict[str, Any]:
        return {"enabled": self.enabled, "seed": self.seed, "generator_version": GENERATOR_VERSION, "cells": self.active_cells(t),
                "valley_fog": self.valley_fog, "orographic": self.orographic, "sun_elevation_proxy_deg": self.sun_elevation_proxy_deg(),
                "data_type": "REFERENCE_TRUTH"}

    def forecast(self, t: float, rng: np.random.Generator) -> dict[str, Any]:
        """Relay forecast issued at the last 60 s boundary: noisy positions, projected to a 10 min horizon."""
        if not self.enabled:
            return {"status": "NOT_APPLICABLE", "reason": "scenario has no dynamic weather", "data_type": "NOT_APPLICABLE"}
        if not self.relay_available:
            return {"status": "UNAVAILABLE", "reason": "fictional weather relay FT-WX-RELAY-01 not reporting", "data_type": "UNAVAILABLE"}
        issued = math.floor(t / FORECAST_PERIOD_S) * FORECAST_PERIOD_S
        frng = np.random.default_rng(self.seed * 7919 + int(issued))  # same issue -> same product
        cells = []
        for s in self.active_cells(issued):
            pos_sigma = 800.0
            cells.append({"id": s["id"], "kind": s["kind"], "label": s["label"],
                          "x_m": round(s["x_m"] + float(frng.normal(0, pos_sigma)), 0), "y_m": round(s["y_m"] + float(frng.normal(0, pos_sigma)), 0),
                          "radius_m": round(s["radius_m"] * float(frng.uniform(0.85, 1.15)), 0),
                          "intensity_class": "STRONG" if s["intensity"] > 0.7 else ("MODERATE" if s["intensity"] > 0.35 else "WEAK"),
                          "motion": s["motion"], "position_uncertainty_m": pos_sigma,
                          "uncertainty_growth_m_per_min": 200.0})
        return {"status": "AVAILABLE", "issued_sim_s": issued, "age_s": round(t - issued, 1), "horizon_s": FORECAST_HORIZON_S,
                "valid_until_sim_s": issued + FORECAST_HORIZON_S, "cells": cells, "source": "FT-WX-RELAY-01 (fictional civil weather relay)",
                "data_type": "PREDICTION", "label": "projected under stated assumptions (constant motion, constant intensity class)",
                "invalidation_rule": "superseded by the next issue; void if relay reports outage or after the horizon",
                "sun_elevation_proxy_deg": self.sun_elevation_proxy_deg()}
