"""Default laboratory scenario configuration and scenario validation (FDD §17, handbook §76)."""
from __future__ import annotations

import copy
from typing import Any

from .faults import FAULT_CASE_INDEX
from .model import PRECIPITATION_LEVELS, SUBSYSTEM_CONDITIONS, TURBULENCE_LEVELS
from .sources import NODES, SOURCE_INDEX, SOURCES
from .terrain import TERRAINS
import re

WORLD_ID_RE = re.compile(r"^FT-[A-Z0-9][A-Z0-9-]{2,40}$")
WEATHER_KINDS = ("shower", "stratiform", "fog_bank", "haze")

CONFIG_SCHEMA_VERSION = "1.0"

_DEFAULT: dict[str, Any] = {
    "schema_version": CONFIG_SCHEMA_VERSION,
    "duration_s": 900,
    "seed": 20261204,
    "aircraft": {"model": "GRAM-1", "initial": {"altitude_m": 1500.0, "ias_kt": 250.0, "heading_deg": 90.0,
                                                "x_m": -6000.0, "y_m": -6000.0,
                                                "fuel_kg": {"L": 1600.0, "C": 1800.0, "R": 1600.0}}},
    "flight_profile": [
        {"t_s": 0, "altitude_m": 1500.0, "ias_kt": 250.0, "heading_deg": 90.0},
        {"t_s": 30, "altitude_m": 3000.0, "ias_kt": 270.0, "heading_deg": 90.0},
        {"t_s": 120, "altitude_m": 3000.0, "ias_kt": 270.0, "heading_deg": 0.0},
        {"t_s": 210, "altitude_m": 3600.0, "ias_kt": 280.0, "heading_deg": 270.0},
        {"t_s": 330, "altitude_m": 3600.0, "ias_kt": 280.0, "heading_deg": 180.0},
        {"t_s": 420, "altitude_m": 2400.0, "ias_kt": 260.0, "heading_deg": 90.0},
        {"t_s": 540, "altitude_m": 2400.0, "ias_kt": 260.0, "heading_deg": 0.0},
        {"t_s": 630, "altitude_m": 3000.0, "ias_kt": 270.0, "heading_deg": 270.0},
        {"t_s": 750, "altitude_m": 3000.0, "ias_kt": 270.0, "heading_deg": 180.0},
    ],
    "environment": {"time_of_day_h": 10.5, "visibility_km": 25.0, "cloud_cover_okta": 3, "cloud_base_m": 1800.0,
                    "temperature_offset_c": 0.0, "qnh_hpa": 1013.25, "precipitation": "none", "turbulence": "light",
                    "wind_dir_deg": 270.0, "wind_speed_kt": 15.0, "terrain": "FT-HIGHLANDS-01"},
    "traffic": {"count": 4, "seed": 7},
    "sources": {"enabled": [s.id for s in SOURCES]},
    "network_nodes": NODES,
    "subsystem_conditions": [],
    "planned_faults": [],
    "recording": {"enabled": True, "retention_class": "unselected-raw-30d"},
    "acceptance": {"criteria": [
        {"id": "AC-1", "description": "Every injected data-path fault test is detected by the validator or quality monitor."},
        {"id": "AC-2", "description": "Recording completeness 100% when no storage fault test is active."},
        {"id": "AC-3", "description": "No advisory is issued without an independent-check result."}]},
    "pilot_visibility": {"show_fault_labels": False},
}


def default_config() -> dict[str, Any]:
    return copy.deepcopy(_DEFAULT)


ENV_LIMITS = {"time_of_day_h": (0.0, 24.0), "visibility_km": (0.1, 100.0), "cloud_cover_okta": (0, 8),
              "cloud_base_m": (100.0, 12000.0), "temperature_offset_c": (-40.0, 40.0), "qnh_hpa": (950.0, 1050.0),
              "wind_dir_deg": (0.0, 360.0), "wind_speed_kt": (0.0, 80.0)}


def validate_environment(env: dict[str, Any], partial: bool = False) -> list[str]:
    errs = []
    for k, (lo, hi) in ENV_LIMITS.items():
        if k not in env:
            if not partial:
                errs.append(f"environment.{k} is required")
            continue
        v = env[k]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            errs.append(f"environment.{k}={v!r} outside permitted range [{lo}, {hi}]")
    if "precipitation" in env and env["precipitation"] not in PRECIPITATION_LEVELS:
        errs.append(f"environment.precipitation must be one of {sorted(PRECIPITATION_LEVELS)}")
    elif "precipitation" not in env and not partial:
        errs.append("environment.precipitation is required")
    if "turbulence" in env and env["turbulence"] not in TURBULENCE_LEVELS:
        errs.append(f"environment.turbulence must be one of {sorted(TURBULENCE_LEVELS)}")
    elif "turbulence" not in env and not partial:
        errs.append("environment.turbulence is required")
    if "terrain" in env and env["terrain"] not in TERRAINS and not (isinstance(env["terrain"], str) and WORLD_ID_RE.match(env["terrain"])):
        errs.append(f"environment.terrain must be a fictional terrain world id (FT-...); built-in: {sorted(TERRAINS)}")
    elif "terrain" not in env and not partial:
        errs.append("environment.terrain is required")
    if "terrain_revision" in env and (not isinstance(env["terrain_revision"], int) or env["terrain_revision"] < 1):
        errs.append("environment.terrain_revision must be a positive integer")
    unknown = set(env) - set(ENV_LIMITS) - {"precipitation", "turbulence", "terrain", "terrain_revision", "terrain_spec"}
    if unknown:
        errs.append(f"unknown environment fields: {sorted(unknown)}")
    return errs


def validate_weather(w: Any) -> list[str]:
    """Optional release 1.1 dynamic-weather block. Absent -> static release 1.0 weather."""
    if w is None:
        return []
    if not isinstance(w, dict):
        return ["weather must be an object"]
    errs = []
    unknown = set(w) - {"cells", "kinds", "seed", "valley_fog", "orographic"}
    if unknown:
        errs.append(f"unknown weather fields: {sorted(unknown)}")
    c = w.get("cells", 0)
    if not isinstance(c, int) or isinstance(c, bool) or not 0 <= c <= 12:
        errs.append("weather.cells must be an integer 0-12")
    k = w.get("kinds")
    if k is not None and (not isinstance(k, list) or not k or any(x not in WEATHER_KINDS for x in k)):
        errs.append(f"weather.kinds must be a non-empty list drawn from {list(WEATHER_KINDS)}")
    if "seed" in w and (not isinstance(w["seed"], int) or w["seed"] < 0):
        errs.append("weather.seed must be a non-negative integer")
    for b in ("valley_fog", "orographic"):
        if b in w and not isinstance(w[b], bool):
            errs.append(f"weather.{b} must be boolean")
    return errs


def validate_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Validate a scenario configuration. Never repairs: returns explicit errors and warnings."""
    errs: list[str] = []
    warns: list[str] = []
    if not isinstance(cfg, dict):
        return {"valid": False, "errors": ["configuration must be an object"], "warnings": []}
    if cfg.get("schema_version") != CONFIG_SCHEMA_VERSION:
        errs.append(f"schema_version must be {CONFIG_SCHEMA_VERSION}")
    d = cfg.get("duration_s")
    if not isinstance(d, (int, float)) or not 10 <= d <= 14400:
        errs.append("duration_s must be between 10 and 14400")
    seed = cfg.get("seed")
    if not isinstance(seed, int) or seed < 0:
        errs.append("seed must be a non-negative integer (reproducibility)")
    ac = cfg.get("aircraft", {})
    if ac.get("model") != "GRAM-1":
        errs.append("aircraft.model must be GRAM-1 (only registered generic model)")
    init = ac.get("initial", {})
    for k, lo, hi in (("altitude_m", 100, 12000), ("ias_kt", 120, 450), ("heading_deg", 0, 360)):
        v = init.get(k)
        if not isinstance(v, (int, float)) or not lo <= v <= hi:
            errs.append(f"aircraft.initial.{k} must be within [{lo}, {hi}]")
    fuel = init.get("fuel_kg", {})
    if set(fuel) != {"L", "C", "R"} or any(not isinstance(v, (int, float)) or not 0 <= v <= 3000 for v in fuel.values()):
        errs.append("aircraft.initial.fuel_kg must define L, C, R in [0, 3000] kg")
    prof = cfg.get("flight_profile", [])
    if not prof:
        errs.append("flight_profile must contain at least one segment")
    last = -1
    for i, seg in enumerate(prof):
        t = seg.get("t_s")
        if not isinstance(t, (int, float)) or t < 0:
            errs.append(f"flight_profile[{i}].t_s invalid")
            continue
        if t <= last:
            errs.append(f"flight_profile[{i}].t_s must be strictly increasing")
        last = t
        for k, lo, hi in (("altitude_m", 300, 12000), ("ias_kt", 150, 420), ("heading_deg", 0, 360)):
            v = seg.get(k)
            if not isinstance(v, (int, float)) or not lo <= v <= hi:
                errs.append(f"flight_profile[{i}].{k} must be within [{lo}, {hi}]")
    errs += validate_environment(cfg.get("environment", {}))
    tr = cfg.get("traffic", {})
    if not isinstance(tr.get("count"), int) or not 0 <= tr["count"] <= 12:
        errs.append("traffic.count must be an integer 0-12 (neutral synthetic traffic only)")
    en = cfg.get("sources", {}).get("enabled", [])
    bad = [s for s in en if s not in SOURCE_INDEX]
    if bad:
        errs.append(f"unknown sources: {bad}")
    crit = [s.id for s in SOURCES if s.critical and s.id not in en]
    if crit:
        warns.append(f"critical sources disabled (instruments will show UNAVAILABLE): {crit}")
    for i, pf in enumerate(cfg.get("planned_faults", [])):
        case = FAULT_CASE_INDEX.get(pf.get("test_case_id"))
        if case is None:
            errs.append(f"planned_faults[{i}].test_case_id unknown")
            continue
        if not isinstance(pf.get("at_s"), (int, float)) or not 0 <= pf["at_s"] < (d or 0):
            errs.append(f"planned_faults[{i}].at_s must be within the scenario duration")
        it = pf.get("intensity", 50)
        if not isinstance(it, int) or it % 5 or not 0 <= it <= 100:
            errs.append(f"planned_faults[{i}].intensity must be 0-100 in 5% steps")
        du = pf.get("duration_s", 15)
        if not isinstance(du, int) or not 1 <= du <= 60:
            errs.append(f"planned_faults[{i}].duration_s must be 1-60")
        tgt = pf.get("target")
        if case["target_kind"] == "source" and tgt not in SOURCE_INDEX:
            errs.append(f"planned_faults[{i}].target must be a registered source")
        if case["target_kind"] == "node" and tgt not in NODES:
            errs.append(f"planned_faults[{i}].target must be a registered node")
    for i, pc in enumerate(cfg.get("subsystem_conditions", [])):
        if pc.get("kind") not in SUBSYSTEM_CONDITIONS:
            errs.append(f"subsystem_conditions[{i}].kind unknown")
        if not isinstance(pc.get("intensity"), (int, float)) or not 0 < pc["intensity"] <= 1:
            errs.append(f"subsystem_conditions[{i}].intensity must be in (0, 1]")
    errs += validate_weather(cfg.get("weather"))
    nav_off = [s for s in ("NAV-GNSS.X", "NAV-GNSS.Y", "NAV-INS.X", "NAV-INS.Y") if s not in en]
    if nav_off:
        warns.append(f"navigation sources disabled (position estimate and terrain awareness may be UNAVAILABLE): {nav_off}")
    if not isinstance(cfg.get("recording", {}).get("enabled"), bool):
        errs.append("recording.enabled must be boolean")
    return {"valid": not errs, "errors": errs, "warnings": warns}
