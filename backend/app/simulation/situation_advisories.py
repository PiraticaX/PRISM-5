"""Release 1.1 situation advisories (TR-18): terrain clearance, navigation integrity, neutral traffic awareness,
weather, communication link and timing performance.

Inputs are pilot-visible products only (navigation estimate, terrain awareness, sensed traffic tracks, weather
observations, link observations, measured latency); never reference truth. Every advisory states its evidence
class, assumptions and, where relevant, a labelled projection. "Safety options" are listed for the pilot's own
review: they are not commands, are never executed by the system, and each review is recorded and audited.
No probability or certainty percentage is given.
"""
from __future__ import annotations

from typing import Any

from .advisories import Draft, _ev

CATEGORIES = {
    "data-quality": "Data quality and observation availability",
    "security": "Record authentication",
    "subsystem-health": "Synthetic aircraft subsystem health",
    "terrain-clearance": "Terrain clearance over fictional terrain",
    "navigation-integrity": "Navigation integrity",
    "traffic-awareness": "Neutral civil traffic awareness",
    "weather": "Weather",
    "communication-link": "Generic laboratory data link",
    "timing-performance": "Timing and processing performance",
}

OPTIONS_NOTE = "Options for the pilot's own review. Not commands; nothing is executed automatically."

DEFAULT_OPTIONS = {
    "data-quality": ["Cross-check the affected value against redundant sources", "Treat the affected value as unreliable until restored"],
    "security": ["Treat records from the affected source as untrusted", "Report to the laboratory controller"],
    "subsystem-health": ["Review the affected subsystem page and trend", "Apply the laboratory checklist for the subsystem"],
}


def _alt_evidence(view) -> list[dict[str, Any]]:
    return [e for e in (_ev(view, s) for s in view.groups.get("ALT", [])) if e]


def rule_terrain(view) -> list[Draft]:
    ta = view.terrain_aw
    out: list[Draft] = []
    if ta.get("status") == "UNAVAILABLE" and ta.get("tile_id") and "tile" in (ta.get("reason") or ""):
        out.append(Draft(key=f"terrain:data:{ta['tile_id']}", category="terrain-clearance", advisory_type="TERRAIN_DATA_UNAVAILABLE",
                         severity="caution", title=f"Terrain data unavailable for tile {ta['tile_id']}", subsystem="terrain-awareness",
                         evidence=_alt_evidence(view), missing=[ta["reason"]], limitations=["no terrain clearance can be computed here"],
                         explanation="The terrain database tile under the estimated position cannot be read, so terrain clearance is "
                                     "not computed. The absence of a terrain caution here does not indicate clearance.",
                         uncertainty="clearance unknown", params={"tile": ta["tile_id"], "status": ta["status"]},
                         evidence_class="DATA_FEED_STATUS", assumptions=["position estimate is within the named tile"],
                         options=["Use the published safe-clearance altitude for the area", "Confirm position and altitude by other means"]))
    if ta.get("status") != "AVAILABLE" or ta.get("assessment") not in ("REVIEW", "CAUTION"):
        return out
    pr = ta.get("projection") or {}
    lowest = min([ta["height_above_terrain_m"]] + ([pr["min_clearance_m"]] if pr.get("min_clearance_m") is not None else []))
    sev = "warning" if ta["assessment"] == "CAUTION" else "caution"
    msa_ft = round(ta["safe_clearance_m"] / 0.3048, -2)
    out.append(Draft(
        key="terrain:clearance", category="terrain-clearance", advisory_type="TERRAIN_CLEARANCE_" + ta["assessment"], severity=sev,
        title=f"Terrain clearance {ta['assessment'].lower()}: lowest {lowest:.0f} m", subsystem="terrain-awareness",
        evidence=_alt_evidence(view) + [e for e in (_ev(view, s) for s in ("NAV-GNSS.X", "NAV-INS.X", "RALT")) if e],
        missing=[] if ta["cross_check"]["status"] != "NOT_APPLICABLE" else ["radio altimeter not in range: no independent height check"],
        limitations=[f"terrain taken as the maximum within {ta['search_radius_m']:.0f} m (3 sigma of the position estimate)",
                     "fictional procedural terrain database"],
        explanation=f"Current height above the conservative terrain is {ta['height_above_terrain_m']:.0f} m"
                    + (f"; projected minimum {pr['min_clearance_m']:.0f} m at +{pr['min_at_s']:.0f} s" if pr.get("min_clearance_m") is not None else "")
                    + f". Published safe clearance for the area is {ta['safe_clearance_m']:.0f} m ({msa_ft:.0f} ft).",
        uncertainty=f"projection band +/- {pr.get('band_m') or 0:.0f} m; position sigma {view.nav.get('sigma_m')} m",
        params={"lowest_m": lowest, "assessment": ta["assessment"], "height_above_terrain_m": ta["height_above_terrain_m"],
                "projected_min_m": pr.get("min_clearance_m")},
        evidence_class="DERIVED_FROM_OBSERVATIONS",
        assumptions=["altitude observations valid", "constant track, ground speed and vertical speed over the projection",
                     "terrain database tile current"],
        projection={k: pr.get(k) for k in ("horizon_s", "min_clearance_m", "min_at_s", "band_m", "label", "invalidation_rule", "data_type")} if pr else None,
        options=[f"Review a climb toward the published safe clearance ({msa_ft:.0f} ft)", "Review a track away from rising terrain",
                 "Cross-check altitude with the radio altimeter where in range"]))
    return out


def rule_navigation(view) -> list[Draft]:
    nav = view.nav
    mode = nav.get("mode", "UNAVAILABLE")
    ev = [e for e in (_ev(view, s) for s in ("NAV-GNSS.X", "NAV-GNSS.Y", "NAV-INS.X", "NAV-INS.Y")) if e]
    common = dict(category="navigation-integrity", subsystem="navigation", evidence_class="ESTIMATE_WITH_INNOVATION_TEST",
                  assumptions=["INS drift within its declared bound (1.0 m/sqrt(s))", "GNSS sigma as declared (4 m)"])
    if mode == "INS_ONLY (GNSS WITHHELD)" and nav.get("withheld_since_s") is not None and view.t - nav["withheld_since_s"] >= 2.0:
        return [Draft(key="nav:withheld", advisory_type="GNSS_WITHHELD", severity="caution",
                      title="GNSS withheld: disagrees with inertial prediction", evidence=ev, missing=[],
                      limitations=["position coasts on INS; uncertainty grows with time"],
                      explanation=f"GNSS innovation {nav['innovation_m']} m exceeds the {nav['gate_m']} m gate. GNSS is not used; "
                                  f"the estimate coasts on INS (sigma {nav['sigma_m']} m).",
                      uncertainty=f"position sigma {nav['sigma_m']} m, growing", params={"innovation": nav["innovation_m"], "gate": nav["gate_m"]},
                      options=["Treat GNSS-derived information as unreliable", "Cross-check position with terrain and visual references",
                               "Report the GNSS disagreement to the laboratory controller"], **common)]
    if mode == "INS_ONLY":
        return [Draft(key="nav:gnss_missing", advisory_type="GNSS_UNAVAILABLE", severity="caution", title="GNSS unavailable: inertial only",
                      evidence=ev, missing=["no current GNSS position"], limitations=["position uncertainty grows with time"],
                      explanation=f"No usable GNSS; position from INS with sigma {nav['sigma_m']} m.",
                      uncertainty=f"position sigma {nav['sigma_m']} m, growing", params={"sigma": nav["sigma_m"]},
                      options=["Monitor position uncertainty", "Prefer conservative terrain clearance while GNSS is unavailable"], **common)]
    if mode == "UNAVAILABLE":
        return [Draft(key="nav:none", advisory_type="POSITION_UNAVAILABLE", severity="warning", title="Position estimate unavailable",
                      evidence=ev, missing=["no usable GNSS or INS position"], limitations=["terrain and traffic products unavailable"],
                      explanation="Neither GNSS nor INS provides a usable position.", uncertainty="position unknown", params={},
                      options=["Use published safe-clearance altitudes", "Report to the laboratory controller"], **common)]
    return []


def rule_traffic(view) -> list[Draft]:
    out = []
    for tr in view.tracks:
        cpa = tr.get("cpa")
        if not cpa or tr["status"] == "STALE" or cpa["t_s"] > 60 or cpa["distance_m"] - cpa["uncertainty_m"] > 1500:
            continue
        rel = tr.get("rel_alt_m")
        if rel is not None and abs(rel) > 300 + 3 * 15:
            continue
        out.append(Draft(
            key=f"traffic:{tr['track_id']}", category="traffic-awareness", advisory_type="TRAFFIC_PROXIMITY", severity="caution",
            title=f"Neutral traffic {tr['track_id']}: projected close approach", subsystem="traffic",
            evidence=[], missing=[] if rel is not None else ["traffic altitude unknown (no cooperative report)"],
            limitations=[f"track status {tr['status']}, sources {', '.join(tr['sources']) or 'none'}", "abstract sensing model"],
            explanation=f"Track {tr['track_id']} at {tr['range_m']:.0f} m, bearing {tr['bearing_deg']:.0f} deg; projected closest approach "
                        f"{cpa['distance_m']:.0f} m (+/- {cpa['uncertainty_m']:.0f} m) in {cpa['t_s']:.0f} s"
                        + (f", relative altitude {rel:+.0f} m." if rel is not None else "; relative altitude unknown."),
            uncertainty=f"closest-approach uncertainty +/- {cpa['uncertainty_m']:.0f} m",
            params={"distance_m": cpa["distance_m"], "uncertainty_m": cpa["uncertainty_m"], "t_s": cpa["t_s"], "rel_alt_m": rel,
                    "track_id": tr["track_id"]},
            evidence_class="DERIVED_TRACK", assumptions=["constant velocity for both aircraft", "track association correct"],
            projection={k: cpa.get(k) for k in ("t_s", "distance_m", "uncertainty_m", "horizon_s", "label", "data_type")},
            options=["Maintain visual lookout in the indicated bearing", "Review a change of heading or altitude to increase separation",
                     "Confirm the traffic with the laboratory controller"]))
    return out


def rule_weather(view) -> list[Draft]:
    w = view.weather
    out = []
    obs = w.get("observed") or {}
    vis = (obs.get("VIS") or {})
    ev = [e for e in (_ev(view, s) for s in ("ENV.VIS", "ENV.PRECIP", "ENV.OAT")) if e]
    if vis.get("value") is not None and vis.get("validity") in ("VALID", "DEGRADED") and vis["value"] < 3.0:
        out.append(Draft(key="wx:vis", category="weather", advisory_type="LOW_VISIBILITY", severity="caution",
                         title=f"Low observed visibility {vis['value']:.1f} km", subsystem="weather", evidence=ev, missing=[],
                         limitations=["single visibility sensor", "visual traffic contacts limited"],
                         explanation="Observed visibility is below 3 km; visual contact with terrain and traffic is limited.",
                         uncertainty="sensor sigma 0.3 km", params={"vis_km": vis["value"]}, evidence_class="OBSERVATION",
                         assumptions=["visibility observation representative of the flight path"],
                         options=["Review the relay forecast for the cell extent", "Increase reliance on instrument-derived products"]))
    ic = w.get("icing_proxy") or {}
    if ic.get("status") == "POSSIBLE":
        out.append(Draft(key="wx:icing", category="weather", advisory_type="ICING_PROXY_POSSIBLE", severity="caution",
                         title="Icing conditions possible (proxy)", subsystem="weather", evidence=ev, missing=["no icing detector modelled"],
                         limitations=[ic.get("limitation", "")], explanation=f"Proxy basis: {ic.get('basis')}.",
                         uncertainty="proxy only; ESTIMATE", params={"status": ic["status"]}, evidence_class="ESTIMATE",
                         assumptions=["visible moisture indicated by precipitation or low visibility"],
                         options=["Review a change of altitude out of the temperature band", "Monitor airspeed and engine indications"]))
    turb = w.get("turbulence_index") or {}
    if turb.get("class") in ("MODERATE", "SEVERE"):
        out.append(Draft(key="wx:turb", category="weather", advisory_type="TURBULENCE_INDEX", severity="caution",
                         title=f"{turb['class'].title()} turbulence index", subsystem="weather",
                         evidence=[e for e in [_ev(view, "STRUCT.NZ")] if e], missing=[], limitations=["derived from load-factor variability only"],
                         explanation=f"Load-factor standard deviation {turb['value']} g over 5 s.", uncertainty="derived index",
                         params={"value": turb["value"]}, evidence_class="DERIVED_FROM_OBSERVATIONS",
                         assumptions=["load-factor variability caused by atmospheric turbulence"],
                         options=["Review a reduction toward the turbulence-penetration speed", "Review the forecast for the cell extent"]))
    if (w.get("forecast") or {}).get("status") == "UNAVAILABLE":
        out.append(Draft(key="wx:relay", category="weather", advisory_type="FORECAST_UNAVAILABLE", severity="advisory",
                         title="Weather relay forecast unavailable", subsystem="weather", evidence=[], missing=[w["forecast"]["reason"]],
                         limitations=["no forecast of cell motion"], explanation="The fictional weather relay is not reporting.",
                         uncertainty="weather ahead unknown", params={"status": "UNAVAILABLE"}, evidence_class="DATA_FEED_STATUS", assumptions=[],
                         options=["Rely on current observations", "Report to the laboratory controller"]))
    return out


def rule_link(view) -> list[Draft]:
    snr, lat = _ev(view, "RF-1.SNR"), _ev(view, "RF-1.LAT")
    reasons = []
    if snr and snr["validity"] in ("VALID", "DEGRADED") and snr["value"] < 10.0:
        reasons.append(f"SNR {snr['value']:.1f} dB < 10 dB")
    if lat and lat["validity"] in ("VALID", "DEGRADED") and lat["value"] > 250.0:
        reasons.append(f"latency {lat['value']:.0f} ms > 250 ms")
    if not reasons:
        return []
    return [Draft(key="link:degraded", category="communication-link", advisory_type="LINK_DEGRADED", severity="caution",
                  title="Generic data link degraded", subsystem="communication", evidence=[e for e in (snr, lat) if e], missing=[],
                  limitations=["abstract link model"], explanation="; ".join(reasons) + ".", uncertainty="sensor sigma 1 dB / 5 ms",
                  params={"snr": snr["value"] if snr else None, "lat": lat["value"] if lat else None}, evidence_class="OBSERVATION",
                  assumptions=["link observations representative"],
                  options=["Expect delayed laboratory data", "Report to the laboratory controller"])]


def rule_timing(view) -> list[Draft]:
    s = view.latency
    st = (s.get("stages") or {}).get("total_server") or {}
    if st.get("n", 0) < 50 or st.get("p95") is None or st["p95"] <= 40.0:
        return []
    return [Draft(key="timing:budget", category="timing-performance", advisory_type="LATENCY_BUDGET_EXCEEDED", severity="advisory",
                  title=f"Server processing p95 {st['p95']:.1f} ms exceeds the 40 ms laboratory budget", subsystem="timing",
                  evidence=[], missing=[] if "p95" in (s["stages"].get("end_to_end") or {}) else ["no client end-to-end reports"],
                  limitations=["measured on this host; laboratory budget, not a claim"],
                  explanation=f"Measured over the last {st['n']} frames.", uncertainty="p95 of measured samples",
                  params={"p95": st["p95"], "n": st["n"]}, evidence_class="MEASUREMENT", assumptions=["host load representative"],
                  options=["Treat displayed data as potentially delayed", "Reduce host load or detached windows"])]


RULES = [rule_terrain, rule_navigation, rule_traffic, rule_weather, rule_link, rule_timing]


def evaluate(view) -> list[Draft]:
    out: list[Draft] = []
    for r in RULES:
        out.extend(r(view))
    return out


TYPES = {"TERRAIN_DATA_UNAVAILABLE", "TERRAIN_CLEARANCE_REVIEW", "TERRAIN_CLEARANCE_CAUTION", "GNSS_WITHHELD", "GNSS_UNAVAILABLE",
         "POSITION_UNAVAILABLE", "TRAFFIC_PROXIMITY", "LOW_VISIBILITY", "ICING_PROXY_POSSIBLE", "TURBULENCE_INDEX",
         "FORECAST_UNAVAILABLE", "LINK_DEGRADED", "LATENCY_BUDGET_EXCEEDED"}


def independent_check(d: Draft) -> tuple[str, str]:
    """Separate re-derivation from the advisory's recorded parameters and evidence (own thresholds)."""
    p = d.params
    t = d.advisory_type
    if t.startswith("TERRAIN_CLEARANCE"):
        lo = p["lowest_m"]
        expect = "CAUTION" if lo < 150 else ("REVIEW" if lo < 300 else "CLEAR")
        return ("CONFIRMED" if expect == p["assessment"] else "NOT_CONFIRMED"), f"lowest {lo:.1f} m -> {expect}"
    if t == "GNSS_WITHHELD":
        return ("CONFIRMED" if p["innovation"] > p["gate"] else "NOT_CONFIRMED"), f"innovation {p['innovation']} vs gate {p['gate']}"
    if t == "TRAFFIC_PROXIMITY":
        ok = p["distance_m"] - p["uncertainty_m"] <= 1500 and p["t_s"] <= 60
        return ("CONFIRMED" if ok else "NOT_CONFIRMED"), f"CPA {p['distance_m']} m +/- {p['uncertainty_m']} m at {p['t_s']} s"
    if t == "LOW_VISIBILITY":
        vals = [e["value"] for e in d.evidence if e.get("source_id") == "ENV.VIS"]
        if vals:
            return ("CONFIRMED" if vals[0] < 3.0 else "NOT_CONFIRMED"), f"ENV.VIS {vals[0]:.2f} km"
    if t == "LINK_DEGRADED":
        snr = next((e["value"] for e in d.evidence if e.get("source_id") == "RF-1.SNR"), None)
        lat = next((e["value"] for e in d.evidence if e.get("source_id") == "RF-1.LAT"), None)
        ok = (snr is not None and snr < 10.0) or (lat is not None and lat > 250.0)
        return ("CONFIRMED" if ok else "NOT_CONFIRMED"), f"SNR {'n/a' if snr is None else f'{snr:.1f}'} dB, latency {'n/a' if lat is None else f'{lat:.0f}'} ms"
    if t == "LATENCY_BUDGET_EXCEEDED":
        return ("CONFIRMED" if p["p95"] > 40.0 else "NOT_CONFIRMED"), f"p95 {p['p95']:.1f} ms over {p['n']} frames"
    if t in ("TERRAIN_DATA_UNAVAILABLE", "FORECAST_UNAVAILABLE", "GNSS_UNAVAILABLE", "POSITION_UNAVAILABLE"):
        st = p.get("status", "UNAVAILABLE")
        return ("CONFIRMED" if st == "UNAVAILABLE" or t in ("GNSS_UNAVAILABLE", "POSITION_UNAVAILABLE") and d.missing else "NOT_CONFIRMED"), \
            f"recorded data-feed status {st}"
    if t == "ICING_PROXY_POSSIBLE":
        v = {e["source_id"]: e["value"] for e in d.evidence if isinstance(e.get("value"), (int, float))}
        if "ENV.OAT" in v:
            moist = v.get("ENV.PRECIP", 0.0) > 0.2 or v.get("ENV.VIS", 99.0) < 2.0
            ok = -15.0 <= v["ENV.OAT"] <= 2.0 and moist
            return ("CONFIRMED" if ok else "NOT_CONFIRMED"), f"OAT {v['ENV.OAT']:.1f} C, moisture {'yes' if moist else 'no'}"
    if t == "TURBULENCE_INDEX":
        return ("CONFIRMED" if p["value"] >= 0.15 else "NOT_CONFIRMED"), f"NZ std {p['value']:.3f} g vs 0.15 g"
    return "INSUFFICIENT_EVIDENCE", "evidence insufficient for an independent re-derivation"
