"""Scenario Safety Controller (TR-17): a finite, bounded catalogue of laboratory conditions.

Every condition is a *research stimulus* for sensor resilience, data quality and human decision-making
studies over fictional terrain. Each entry has bounded parameters, a stated effect on the simulation, the
pilot windows it is expected to affect, and observable post-conditions that are checked after application
using pilot-visible products only (never reference truth), so a condition that had no observable effect is
reported as NOT_OBSERVED instead of being assumed to have worked.

This module does not model combat, threats, adversaries, targeting or engagement (safety boundary). Conditions are sensor
degradation, data-feed outages, weather, neutral civil traffic density and the existing synthetic
subsystem conditions.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from .model import SUBSYSTEM_CONDITIONS

POST_CHECK_TIMEOUT_S = 30.0
MAX_ACTIVE = 8


def _p(name: str, kind: str, lo: float | None = None, hi: float | None = None, default: Any = None, step: float | None = None,
       choices: list[str] | None = None, unit: str = "", help: str = "") -> dict[str, Any]:
    return {"name": name, "type": kind, "min": lo, "max": hi, "default": default, "step": step, "choices": choices, "unit": unit,
            "help": help}


DURATION = _p("duration_s", "number", 10, 600, 120, 10, unit="s", help="Condition clears automatically after this time.")

CATALOGUE: dict[str, dict[str, Any]] = {
    "GNSS_DEGRADATION": {
        "label": "GNSS degradation (noise and offset)", "category": "navigation-sensor",
        "description": "Increases simulated GNSS noise and adds a constant position offset. Tests the GNSS/INS innovation gate.",
        "params": [_p("noise_multiplier", "number", 1, 10, 3, 0.5, help="Multiplier on the declared GNSS sigma"),
                   _p("offset_m", "number", 0, 1000, 300, 10, unit="m", help="Horizontal offset added to GNSS position"), DURATION],
        "windows": ["navigation", "terrain", "advisories"],
        "post_conditions": ["navigation mode leaves GNSS+INS or innovation rises above its usual level"],
    },
    "GNSS_OUTAGE": {
        "label": "GNSS outage", "category": "navigation-sensor",
        "description": "GNSS samples stop being delivered (counted as expected, become MISSING). Position coasts on INS.",
        "params": [DURATION], "windows": ["navigation", "terrain", "advisories"],
        "post_conditions": ["navigation mode becomes INS_ONLY", "GNSS source status becomes MISSING"],
    },
    "RF_LINK_DEGRADATION": {
        "label": "Generic radio-link degradation", "category": "communication",
        "description": "Reduces abstract link SNR and adds latency on the generic laboratory data link.",
        "params": [_p("snr_loss_db", "number", 0, 25, 15, 1, unit="dB"), _p("added_latency_ms", "number", 0, 500, 250, 10, unit="ms"), DURATION],
        "windows": ["link", "advisories"], "post_conditions": ["observed RF-1.SNR falls below 12 dB or RF-1.LAT rises above 200 ms"],
    },
    "WEATHER_RELAY_OUTAGE": {
        "label": "Fictional weather relay outage", "category": "data-feed",
        "description": "The fictional civil weather relay FT-WX-RELAY-01 stops reporting: no forecast and no ground QNH.",
        "params": [DURATION], "windows": ["weather", "advisories"],
        "post_conditions": ["weather forecast status becomes UNAVAILABLE"],
    },
    "NOTICE_FEED_OUTAGE": {
        "label": "Fictional notice feed outage", "category": "data-feed",
        "description": "The fictional notice feed FT-NOTICE-01 stops: obstacle notices and area notices become UNAVAILABLE.",
        "params": [DURATION], "windows": ["notices"], "post_conditions": ["notices status becomes UNAVAILABLE"],
    },
    "TERRAIN_TILE_UNAVAILABLE": {
        "label": "Terrain database tile unavailable", "category": "data-feed",
        "description": "The terrain tile under the aircraft (or a named tile) cannot be read; no terrain clearance is computed there.",
        "params": [_p("tile", "text", default="CURRENT", help="Tile id T00..T33 (row, column), or CURRENT for the tile under the aircraft"), DURATION],
        "windows": ["terrain", "advisories"], "post_conditions": ["terrain awareness becomes UNAVAILABLE while over the tile"],
    },
    "TRANSPONDER_OFF": {
        "label": "Neutral traffic cooperative reports stop", "category": "traffic",
        "description": "Cooperative position reports from neutral civil traffic stop; tracks rely on range-bearing sensing only "
                       "and lose altitude.",
        "params": [_p("traffic", "text", default="ALL", help="Traffic id (e.g. TFC-02) or ALL"), DURATION],
        "windows": ["traffic", "advisories"], "post_conditions": ["no traffic track remains cooperative after 5 s"],
    },
    "TRAFFIC_DENSITY": {
        "label": "Neutral civil traffic density", "category": "traffic",
        "description": "Sets the number of neutral synthetic civil aircraft (0-12). Not reverted automatically.",
        "params": [_p("count", "integer", 0, 12, 8, 1)], "windows": ["traffic", "environment"],
        "post_conditions": ["traffic track count changes toward the requested density"],
    },
    "WEATHER_CELL": {
        "label": "Weather cell ahead", "category": "weather",
        "description": "Adds a moving weather cell a set distance ahead of the aircraft. Requires a scenario with dynamic weather.",
        "params": [_p("kind", "choice", choices=["shower", "stratiform", "fog_bank", "haze"], default="shower"),
                   _p("distance_m", "number", 1000, 20000, 5000, 500, unit="m"), _p("intensity", "number", 0.2, 1.0, 0.8, 0.1), DURATION],
        "windows": ["weather", "environment", "advisories"],
        "post_conditions": ["observed precipitation or visibility changes, or the next relay forecast lists the cell"],
    },
    "SUBSYSTEM_CONDITION": {
        "label": "Synthetic subsystem condition", "category": "aircraft-health",
        "description": "Applies one of the existing synthetic subsystem conditions (engine, hydraulic, electrical, fuel, structural).",
        "params": [_p("kind", "choice", choices=sorted(SUBSYSTEM_CONDITIONS), default="ENG1_EGT_RISE"),
                   _p("intensity", "number", 0.1, 1.0, 0.5, 0.1), DURATION],
        "windows": ["systems", "advisories"], "post_conditions": ["an observable subsystem value leaves its nominal range or an advisory is issued"],
    },
}


def validate_params(kind: str, params: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Bound-check parameters. Never repairs: unknown or out-of-range values are errors."""
    entry = CATALOGUE.get(kind)
    if entry is None:
        return {}, [f"unknown condition kind {kind!r}; allowed: {sorted(CATALOGUE)}"]
    errs: list[str] = []
    spec = {p["name"]: p for p in entry["params"]}
    unknown = set(params) - set(spec)
    if unknown:
        errs.append(f"unknown parameters: {sorted(unknown)}")
    out: dict[str, Any] = {}
    for name, p in spec.items():
        v = params.get(name, p["default"])
        if p["type"] in ("number", "integer"):
            if not isinstance(v, (int, float)) or isinstance(v, bool) or (p["type"] == "integer" and int(v) != v):
                errs.append(f"{name} must be a {p['type']}")
                continue
            if not p["min"] <= v <= p["max"]:
                errs.append(f"{name}={v} outside permitted range [{p['min']}, {p['max']}]")
                continue
        elif p["type"] == "choice":
            if v not in p["choices"]:
                errs.append(f"{name} must be one of {p['choices']}")
                continue
        elif p["type"] == "text":
            if not isinstance(v, str) or not 1 <= len(v) <= 16 or not all(c.isalnum() or c == "-" for c in v):
                errs.append(f"{name} must be 1-16 letters, digits or hyphens")
                continue
        out[name] = v
    return out, errs


@dataclass
class Applied:
    id: str
    kind: str
    params: dict[str, Any]
    by: str
    start_s: float
    end_s: float | None
    undo: Callable[[], None]
    checks: list[dict[str, Any]] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)
    cleared_s: float | None = None
    clear_reason: str | None = None

    def active(self, t: float) -> bool:
        return self.cleared_s is None and (self.end_s is None or t < self.end_s)

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "label": CATALOGUE[self.kind]["label"], "params": self.params, "by": self.by,
                "start_s": round(self.start_s, 2), "end_s": None if self.end_s is None else round(self.end_s, 2),
                "cleared_s": None if self.cleared_s is None else round(self.cleared_s, 2), "clear_reason": self.clear_reason,
                "post_conditions": self.checks, "detail": self.detail}


class SafetyController:
    def __init__(self, rt):
        self.rt = rt
        self.items: list[Applied] = []
        self.n = 0

    # ------------------------------------------------------------------ preview
    def preview(self, kind: str, params: dict[str, Any]) -> dict[str, Any]:
        clean, errs = validate_params(kind, params)
        entry = CATALOGUE.get(kind, {})
        blockers = list(errs)
        if not errs:
            blockers += self._blockers(kind, clean)
        active = [a for a in self.items if a.active(self.rt.model.t)]
        if len(active) >= MAX_ACTIVE:
            blockers.append(f"at most {MAX_ACTIVE} conditions may be active at once")
        return {"kind": kind, "label": entry.get("label"), "params": clean, "valid": not blockers, "errors": blockers,
                "effect": entry.get("description"), "affected_windows": entry.get("windows", []),
                "post_conditions": entry.get("post_conditions", []),
                "reversible": kind != "TRAFFIC_DENSITY", "automatic_clear_s": clean.get("duration_s"),
                "notice": "Laboratory research stimulus on fictional terrain. Not a model of any real system or event."}

    def _blockers(self, kind: str, p: dict[str, Any]) -> list[str]:
        m = self.rt.model
        if kind == "WEATHER_CELL" and (m.weather is None or not m.weather.enabled):
            return ["scenario has no dynamic weather block; add 'weather' to the scenario configuration"]
        if kind == "TERRAIN_TILE_UNAVAILABLE":
            if self.rt.world is None:
                return ["scenario has no fictional terrain world"]
            if p["tile"] != "CURRENT" and p["tile"] not in self._tiles():
                return [f"tile {p['tile']} is not part of world {self.rt.world.spec['world_id']}"]
        if kind == "TRANSPONDER_OFF" and p["traffic"] != "ALL" and p["traffic"] not in {tf["id"] for tf in m.traffic}:
            return [f"traffic {p['traffic']} is not present"]
        return []

    def _tiles(self) -> set[str]:
        from ..world import terrain as wt
        return {f"T{i}{j}" for i in range(wt.TILES) for j in range(wt.TILES)}

    # ------------------------------------------------------------------ apply / clear
    def apply(self, kind: str, params: dict[str, Any], by: str) -> Applied:
        pv = self.preview(kind, params)
        if not pv["valid"]:
            raise ValueError("; ".join(pv["errors"]))
        p = pv["params"]
        rt, m = self.rt, self.rt.model
        lab = m.lab
        t = m.t
        detail: dict[str, Any] = {}
        if kind == "GNSS_DEGRADATION":
            prev = (lab["gnss_noise_mult"], lab["gnss_bias_m"])
            lab["gnss_noise_mult"], lab["gnss_bias_m"] = float(p["noise_multiplier"]), float(p["offset_m"])
            undo = lambda: lab.update(gnss_noise_mult=prev[0], gnss_bias_m=prev[1])  # noqa: E731
        elif kind == "GNSS_OUTAGE":
            lab["gnss_outage"] = True
            undo = lambda: lab.update(gnss_outage=False)  # noqa: E731
        elif kind == "RF_LINK_DEGRADATION":
            prev = (lab["rf_snr_loss_db"], lab["rf_latency_ms"])
            lab["rf_snr_loss_db"], lab["rf_latency_ms"] = float(p["snr_loss_db"]), float(p["added_latency_ms"])
            undo = lambda: lab.update(rf_snr_loss_db=prev[0], rf_latency_ms=prev[1])  # noqa: E731
        elif kind == "WEATHER_RELAY_OUTAGE":
            lab["relay_outage"] = True
            m.weather.relay_available = False

            def undo():
                lab["relay_outage"] = False
                m.weather.relay_available = True
        elif kind == "NOTICE_FEED_OUTAGE":
            lab["notice_feed_outage"] = True
            undo = lambda: lab.update(notice_feed_outage=False)  # noqa: E731
        elif kind == "TERRAIN_TILE_UNAVAILABLE":
            tile = rt.world.tile_of(m.s.x_m, m.s.y_m) if p["tile"] == "CURRENT" else p["tile"]
            if tile is None:
                raise ValueError("aircraft is outside the fictional world; name a tile instead of CURRENT")
            lab["tiles_unavailable"].add(tile)
            detail["tile"] = tile
            undo = lambda: lab["tiles_unavailable"].discard(tile)  # noqa: E731
        elif kind == "TRANSPONDER_OFF":
            ids = {tf["id"] for tf in m.traffic} if p["traffic"] == "ALL" else {p["traffic"]}
            new = ids - lab["transponder_off"]
            lab["transponder_off"].update(new)
            detail["traffic"] = sorted(ids)
            undo = lambda: lab["transponder_off"].difference_update(new)  # noqa: E731
        elif kind == "TRAFFIC_DENSITY":
            detail["previous_count"] = len(m.traffic)
            rt.set_traffic(int(p["count"]), by)
            undo = lambda: None  # noqa: E731
        elif kind == "WEATHER_CELL":
            h = math.radians(m.s.hdg_deg)
            x, y = m.s.x_m + p["distance_m"] * math.sin(h), m.s.y_m + p["distance_m"] * math.cos(h)
            cell = m.weather.add_cell(p["kind"], x, y, float(p["intensity"]), created_s=t, by="safety-controller",
                                      duration_s=float(p["duration_s"]))
            detail["cell_id"] = cell["id"]

            def undo():
                cell["life_s"] = max(0.0, m.t - cell["born_s"])
        elif kind == "SUBSYSTEM_CONDITION":
            c = rt.apply_condition(p["kind"], float(p["intensity"]), float(p["duration_s"]), by, _locked=True)
            detail["condition_id"] = c.id

            def undo():
                c.duration_s = max(0.0, m.t - c.start_s)
        else:  # pragma: no cover - guarded by validate_params
            raise ValueError(kind)
        self.n += 1
        dur = p.get("duration_s")
        a = Applied(id=f"SC-{self.n:03d}", kind=kind, params=p, by=by, start_s=t, end_s=(t + dur) if dur else None, undo=undo,
                    detail=detail, checks=[{"expectation": e, "status": "PENDING", "observed_at_s": None}
                                           for e in CATALOGUE[kind]["post_conditions"]])
        a.baseline = self._observe()
        self.items.append(a)
        rt._emit("controller", "SAFETY_CONDITION_APPLIED", f"{a.id} {CATALOGUE[kind]['label']} applied.", pilot_visible=False,
                 data={"id": a.id, "kind": kind, "params": p, "by": by, **detail})
        return a

    def clear(self, cid: str | None, by: str, reason: str = "cleared by controller") -> int:
        t = self.rt.model.t
        n = 0
        for a in self.items:
            if (cid is None or a.id == cid) and a.active(t):
                a.undo()
                a.cleared_s, a.clear_reason = t, reason
                n += 1
                self.rt._emit("controller", "SAFETY_CONDITION_CLEARED", f"{a.id} cleared ({reason}).", pilot_visible=False,
                              data={"id": a.id, "by": by})
        return n

    # ------------------------------------------------------------------ per-tick
    def _observe(self) -> dict[str, Any]:
        """Pilot-visible quantities used for post-condition checks (never reference truth)."""
        rt = self.rt
        lv = lambda s: (rt.latest.get(s) or {}).get("value") if rt.status.get(s) in ("VALID", "DEGRADED") else None  # noqa: E731
        tracks = rt.traffic_sensing.products(rt, rt.nav)
        return {"nav_mode": rt.nav.get("mode"), "innovation": rt.nav.get("innovation_m"), "gnss_status": rt.status.get("NAV-GNSS.X"),
                "snr": lv("RF-1.SNR"), "lat": lv("RF-1.LAT"), "ta_status": rt.terrain_aw.get("status"),
                "coop_tracks": sum(1 for x in tracks if x["cooperative"]), "tracks": len(tracks),
                "precip": lv("ENV.PRECIP"), "vis": lv("ENV.VIS"), "advisories": len(rt.active_adv),
                "forecast_ok": bool(rt.model.weather and rt.model.weather.relay_available),
                "notices_ok": not rt.model.lab["notice_feed_outage"],
                "out_of_range": sum(1 for s in rt.range_since)}

    def _effect(self, a: Applied, o: dict[str, Any]) -> bool:
        b = a.baseline
        k = a.kind
        if k == "GNSS_DEGRADATION":
            return o["nav_mode"] != "GNSS+INS" or (o["innovation"] or 0) > 3 * max(b["innovation"] or 1.0, 5.0)
        if k == "GNSS_OUTAGE":
            return str(o["nav_mode"]).startswith("INS_ONLY") and o["gnss_status"] == "MISSING"
        if k == "RF_LINK_DEGRADATION":
            return (o["snr"] is not None and o["snr"] < 12) or (o["lat"] is not None and o["lat"] > 200)
        if k == "WEATHER_RELAY_OUTAGE":
            return not o["forecast_ok"]
        if k == "NOTICE_FEED_OUTAGE":
            return not o["notices_ok"]
        if k == "TERRAIN_TILE_UNAVAILABLE":
            return o["ta_status"] == "UNAVAILABLE"
        if k == "TRANSPONDER_OFF":
            return self.rt.model.t - a.start_s >= 5.0 and (o["coop_tracks"] == 0 if a.params["traffic"] == "ALL" else o["coop_tracks"] < b["coop_tracks"])
        if k == "TRAFFIC_DENSITY":
            return o["tracks"] != b["tracks"] or o["tracks"] == a.params["count"]
        if k == "WEATHER_CELL":
            return (o["precip"] or 0) != (b["precip"] or 0) or (o["vis"] or 0) != (b["vis"] or 0)
        if k == "SUBSYSTEM_CONDITION":
            return o["out_of_range"] > b["out_of_range"] or o["advisories"] > b["advisories"]
        return False

    def update(self, t: float) -> None:
        if not self.items:
            return
        o = None
        for a in self.items:
            if a.cleared_s is None and a.end_s is not None and t >= a.end_s:
                a.undo()
                a.cleared_s, a.clear_reason = t, "duration elapsed"
                self.rt._emit("controller", "SAFETY_CONDITION_CLEARED", f"{a.id} cleared (duration elapsed).", pilot_visible=False,
                              data={"id": a.id})
            pending = [c for c in a.checks if c["status"] == "PENDING"]
            if not pending:
                continue
            o = o or self._observe()
            if self._effect(a, o):
                for c in pending:
                    c["status"], c["observed_at_s"] = "OBSERVED", round(t, 2)
                    c["latency_s"] = round(t - a.start_s, 2)
            elif t - a.start_s > POST_CHECK_TIMEOUT_S or a.cleared_s is not None:
                for c in pending:
                    c["status"] = "NOT_OBSERVED"
                    c["note"] = f"no observable effect within {POST_CHECK_TIMEOUT_S:.0f} s (or before clearing)"

    def state(self) -> dict[str, Any]:
        t = self.rt.model.t
        return {"active": [a.as_dict() for a in self.items if a.active(t)], "history": [a.as_dict() for a in self.items[-30:]]}
