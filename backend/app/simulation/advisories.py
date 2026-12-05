"""Deterministic safety / data-quality advisory engine and the independent checker.

Advisories are generated only from *validated observations* the pilot runtime can see — never
from hidden truth. Each advisory onset produces one Decision Receipt (FDD §13). The independent
checker re-evaluates the condition from the evidence snapshot alone, using a separate code path
and its own threshold table, and reports CONFIRMED / NOT_CONFIRMED / INSUFFICIENT_EVIDENCE.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .model import NOMINAL_RANGES

ENGINE_ID = "prism-advisory-rules"
ENGINE_VERSION = "1.1.0"
CHECKER_ID = "prism-independent-check"
CHECKER_VERSION = "1.1.0"

USABLE = ("VALID", "DEGRADED")


@dataclass
class Draft:
    key: str
    category: str
    advisory_type: str
    severity: str
    title: str
    subsystem: str | None
    evidence: list[dict[str, Any]]
    missing: list[str]
    limitations: list[str]
    explanation: str
    uncertainty: str
    params: dict[str, Any] = field(default_factory=dict)
    model_id: str = ENGINE_ID
    model_version: str = ENGINE_VERSION
    evidence_class: str = "VALIDATED_OBSERVATIONS"
    assumptions: list[str] = field(default_factory=list)
    projection: dict[str, Any] | None = None
    options: list[str] = field(default_factory=list)


def _ev(view, sid: str) -> dict[str, Any] | None:
    lv = view.latest.get(sid)
    if lv is None:
        return None
    return {"source_id": sid, "observation_id": lv["observation_id"], "value": lv["value"], "unit": lv["unit"],
            "validity": view.status.get(sid, lv["validity"]), "measurement_time": lv["measurement_time"],
            "age_s": round(view.t - lv["measurement_time"], 3)}


SUBSYSTEM_OF_GROUP = {"HYD-A.P": "hydraulic", "HYD-B.P": "hydraulic", "IAS": "air-data", "ALT": "air-data",
                      "VS": "air-data", "PITCH": "attitude", "ROLL": "attitude", "HDG": "attitude", "LAB-TEMP": "laboratory"}
GROUP_TITLE = {"HYD-A.P": "Hydraulic system A pressure", "HYD-B.P": "Hydraulic system B pressure", "IAS": "Indicated airspeed",
               "ALT": "Altitude", "VS": "Vertical speed", "PITCH": "Pitch attitude", "ROLL": "Roll attitude",
               "HDG": "Heading", "LAB-TEMP": "Laboratory temperature reference"}


def rule_conflicts(view) -> list[Draft]:
    out = []
    for grp, sids in view.groups.items():
        if grp not in view.conflicts:
            continue
        evs = [e for e in (_ev(view, s) for s in sids) if e]
        tol = view.sources[sids[0]].conflict_tolerance
        out.append(Draft(
            key=f"conflict:{grp}", category="data-quality", advisory_type="MEASUREMENT_INCONSISTENCY", severity="caution",
            title=f"{GROUP_TITLE.get(grp, grp)} — measurement inconsistency", subsystem=SUBSYSTEM_OF_GROUP.get(grp),
            evidence=evs, missing=["No third independent source is registered to arbitrate between the two measurements."],
            limitations=["Conflicting measurements; insufficient confidence to determine which source is correct."],
            explanation=(f"Two synthetic measurements of {GROUP_TITLE.get(grp, grp).lower()} disagree by more than the "
                         f"laboratory tolerance of {tol} {view.sources[sids[0]].unit}, so the condition cannot be confirmed. "
                         "Further evidence required."),
            uncertainty="Unknown: disagreement exceeds tolerance; displayed value is the mean and is not confirmed.",
            params={"tolerance": tol, "circular": bool(view.sources[sids[0]].extra.get("circular"))}))
    return out


def rule_missing(view) -> list[Draft]:
    out = []
    for sid, st in view.status.items():
        sd = view.sources[sid]
        if st in ("MISSING", "INVALID") and sd.critical and view.status_age.get(sid, 0.0) >= 2.0:
            last = _ev(view, sid)
            out.append(Draft(
                key=f"missing:{sid}", category="data-quality", advisory_type="OBSERVATION_UNAVAILABLE", severity="caution",
                title=f"{sd.display_name} — observation unavailable", subsystem=sd.subsystem,
                evidence=[last] if last else [],
                missing=[(f"No record from {sid} within freshness criterion {sd.freshness_s:.2f} s for "
                          if st == "MISSING" else f"Every record from {sid} rejected as INVALID by the validator for ") +
                         f"{view.status_age.get(sid, 0):.1f} s."],
                limitations=["Value displayed as UNAVAILABLE; last known value is not current."],
                explanation=f"{sid} has not delivered a valid observation within its approved freshness criterion.",
                uncertainty="Not applicable: no current measurement.",
                params={"freshness_s": sd.freshness_s, "now": view.t}))
    return out


def rule_stale(view) -> list[Draft]:
    out = []
    for sid, st in view.status.items():
        sd = view.sources[sid]
        if st == "STALE" and sd.critical and view.status_age.get(sid, 0.0) >= 2.0:
            e = _ev(view, sid)
            out.append(Draft(
                key=f"stale:{sid}", category="data-quality", advisory_type="STALE_OBSERVATION", severity="caution",
                title=f"{sd.display_name} — stale observation", subsystem=sd.subsystem, evidence=[e] if e else [],
                missing=["Current measurement not available; only aged records received."],
                limitations=["Record age exceeds the approved freshness criterion."],
                explanation=f"Records from {sid} arrive older than {sd.freshness_s:.2f} s.",
                uncertainty="Value may not represent current state.", params={"freshness_s": sd.freshness_s,
                                                                               "received_age_s": view.latest_age_on_receipt.get(sid)}))
    return out


def rule_signature(view) -> list[Draft]:
    out = []
    for sid, n in view.recent_auth_failures.items():
        if n >= 3:
            sd = view.sources[sid]
            out.append(Draft(
                key=f"auth:{sid}", category="security", advisory_type="AUTHENTICATION_FAILURE", severity="caution",
                title=f"{sid} — records failed authentication", subsystem=sd.subsystem,
                evidence=[{"source_id": sid, "rejected_records_last_5s": n, "reason": "SIGNATURE_INVALID",
                           "sample_observation_ids": view.recent_auth_failure_ids.get(sid, [])[:5]}],
                missing=["Rejected records are not used; affected values may be unavailable."],
                limitations=["Laboratory HMAC verification only; does not establish cause."],
                explanation=f"{n} records from {sid} failed node message-authentication in the last 5 s and were rejected.",
                uncertainty="Not applicable.", params={"threshold": 3, "count": n}))
    return out


def rule_ranges(view) -> list[Draft]:
    out = []
    for sid, lv in view.latest.items():
        sd = view.sources[sid]
        if not sd.nominal_key or view.status.get(sid) not in USABLE:
            continue
        lo, hi, unit = NOMINAL_RANGES[sd.nominal_key]
        v = lv["value"]
        if isinstance(v, (int, float)) and not (lo <= v <= hi) and view.range_age.get(sid, 0.0) >= 2.0:
            out.append(Draft(
                key=f"range:{sid}", category="subsystem-health", advisory_type="OUTSIDE_NOMINAL_RANGE",
                severity="warning" if sd.critical else "caution",
                title=f"{sd.display_name} outside laboratory reference range", subsystem=sd.subsystem, evidence=[_ev(view, sid)],
                missing=[] if not sd.redundancy_group else [],
                limitations=["Laboratory reference range for the fictional GRAM-1 model; not an aircraft limitation."],
                explanation=(f"Validated synthetic measurement {v:.2f} {unit} is outside the GRAM-1 laboratory reference range "
                             f"[{lo}, {hi}] {unit} for at least 2 s."),
                uncertainty=f"Measurement noise sigma {sd.sigma} {sd.unit} (generator specification).",
                params={"lo": lo, "hi": hi}))
    return out


def rule_fuel(view) -> list[Draft]:
    out = []
    tanks = [_ev(view, f"FUEL-{t}.QTY") for t in ("L", "C", "R")]
    usable = all(e and e["validity"] in USABLE for e in tanks)
    if usable:
        total = sum(e["value"] for e in tanks)
        if total < NOMINAL_RANGES["FUEL.TOTAL"][0]:
            out.append(Draft(key="fuel:reserve", category="subsystem-health", advisory_type="FUEL_BELOW_RESERVE", severity="warning",
                             title="Total fuel below laboratory reserve", subsystem="fuel", evidence=tanks, missing=[],
                             limitations=["Reserve value is a fictional GRAM-1 laboratory constant."],
                             explanation=f"Sum of validated tank quantities {total:.0f} kg is below the laboratory reserve.",
                             uncertainty="Per-tank sigma 4 kg.", params={"reserve": NOMINAL_RANGES["FUEL.TOTAL"][0]}))
        imb = abs(tanks[0]["value"] - tanks[2]["value"])
        if imb > NOMINAL_RANGES["FUEL.IMBALANCE"][1] and view.fuel_imbalance_age >= 2.0:
            out.append(Draft(key="fuel:imbalance", category="subsystem-health", advisory_type="FUEL_IMBALANCE", severity="caution",
                             title="Left/right fuel imbalance", subsystem="fuel", evidence=[tanks[0], tanks[2]], missing=[],
                             limitations=["Imbalance threshold is a fictional laboratory constant."],
                             explanation=f"Left/right tank difference {imb:.0f} kg exceeds {NOMINAL_RANGES['FUEL.IMBALANCE'][1]} kg.",
                             uncertainty="Difference sigma ~5.7 kg.", params={"limit": NOMINAL_RANGES["FUEL.IMBALANCE"][1]}))
    # quantity-versus-flow consistency (estimated): needs 60 s window
    if view.fuel_balance is not None:
        fb = view.fuel_balance
        if fb["window_s"] >= 60 and fb["discrepancy_kg"] > 25:
            out.append(Draft(
                key="fuel:discrepancy", category="subsystem-health", advisory_type="FUEL_QUANTITY_FLOW_DISCREPANCY",
                severity="warning", title="Fuel quantity decreasing faster than measured consumption", subsystem="fuel",
                evidence=[{"derived": "fuel_balance", **fb}] + [e for e in tanks if e],
                missing=["No direct measurement of fuel loss path exists; cause cannot be determined."],
                limitations=["ESTIMATED: integrates measured fuel flow over the window; sensor noise accumulates."],
                explanation=(f"Over the last {fb['window_s']:.0f} s tank quantities decreased by {fb['qty_drop_kg']:.0f} kg "
                             f"but integrated measured fuel flow accounts for {fb['flow_used_kg']:.0f} kg."),
                uncertainty=f"Estimated discrepancy uncertainty approximately +/-{fb['sigma_kg']:.0f} kg (1 sigma).",
                params={"threshold_kg": 25, **fb}))
    return out


RULES: list[Callable] = [rule_conflicts, rule_missing, rule_stale, rule_signature, rule_ranges, rule_fuel]


def evaluate(view) -> list[Draft]:
    drafts: list[Draft] = []
    for r in RULES:
        drafts.extend(r(view))
    drafts.extend(view.model_drafts)
    from . import situation_advisories as sa
    drafts.extend(sa.evaluate(view))
    for d in drafts:
        if not d.options:
            d.options = list(sa.DEFAULT_OPTIONS.get(d.category, []))
    return drafts


# ----------------------------------------------------------------------------- independent check
_IND_RANGES = {k: (v[0], v[1]) for k, v in NOMINAL_RANGES.items()}


def independent_check(d: Draft, nominal_key_of: dict[str, str | None]) -> dict[str, Any]:
    """Re-derive the advisory condition from its evidence snapshot only."""
    res = "INSUFFICIENT_EVIDENCE"
    detail = ""
    ev = [e for e in d.evidence if e]
    from . import situation_advisories as sa
    if d.advisory_type in sa.TYPES:
        try:
            res, detail = sa.independent_check(d)
        except Exception as exc:
            res, detail = "INSUFFICIENT_EVIDENCE", f"checker could not evaluate evidence: {type(exc).__name__}"
        return {"result": res, "checker": CHECKER_ID, "checker_version": CHECKER_VERSION, "detail": detail}
    try:
        if d.advisory_type == "MEASUREMENT_INCONSISTENCY":
            vals = [e["value"] for e in ev if isinstance(e.get("value"), (int, float))]
            if len(vals) >= 2:
                diff = abs(vals[0] - vals[1])
                if d.params.get("circular"):
                    diff = min(diff, 360 - diff)
                res = "CONFIRMED" if diff > d.params["tolerance"] else "NOT_CONFIRMED"
                detail = f"|a-b| = {diff:.3f} vs tolerance {d.params['tolerance']}"
        elif d.advisory_type == "OBSERVATION_UNAVAILABLE":
            if ev:
                age = d.params["now"] - ev[0]["measurement_time"]
                res = "CONFIRMED" if age > d.params["freshness_s"] else "NOT_CONFIRMED"
                detail = f"last record age {age:.2f} s vs criterion {d.params['freshness_s']:.2f} s"
            else:
                res = "CONFIRMED"
                detail = "no record from source has ever been accepted in this run"
        elif d.advisory_type == "STALE_OBSERVATION":
            age = d.params.get("received_age_s")
            if age is not None:
                res = "CONFIRMED" if age > d.params["freshness_s"] else "NOT_CONFIRMED"
                detail = f"age on receipt {age:.2f} s vs {d.params['freshness_s']:.2f} s"
        elif d.advisory_type == "AUTHENTICATION_FAILURE":
            res = "CONFIRMED" if d.params["count"] >= d.params["threshold"] else "NOT_CONFIRMED"
            detail = f"{d.params['count']} rejected records (threshold {d.params['threshold']})"
        elif d.advisory_type == "OUTSIDE_NOMINAL_RANGE":
            e = ev[0]
            nk = nominal_key_of.get(e["source_id"])
            lo, hi = _IND_RANGES[nk]
            res = "CONFIRMED" if not (lo <= e["value"] <= hi) else "NOT_CONFIRMED"
            detail = f"{e['value']:.3f} vs [{lo}, {hi}]"
        elif d.advisory_type == "FUEL_BELOW_RESERVE":
            total = sum(e["value"] for e in ev)
            res = "CONFIRMED" if total < d.params["reserve"] else "NOT_CONFIRMED"
            detail = f"total {total:.1f} kg vs reserve {d.params['reserve']}"
        elif d.advisory_type == "FUEL_IMBALANCE":
            imb = abs(ev[0]["value"] - ev[1]["value"])
            res = "CONFIRMED" if imb > d.params["limit"] else "NOT_CONFIRMED"
            detail = f"imbalance {imb:.1f} kg vs {d.params['limit']}"
        elif d.advisory_type == "FUEL_QUANTITY_FLOW_DISCREPANCY":
            fb = d.params
            disc = fb["qty_drop_kg"] - fb["flow_used_kg"]
            if disc > 3 * fb["sigma_kg"] and disc > fb["threshold_kg"]:
                res = "CONFIRMED"
            elif disc > fb["threshold_kg"]:
                res = "INSUFFICIENT_EVIDENCE"
            else:
                res = "NOT_CONFIRMED"
            detail = f"discrepancy {disc:.1f} kg; 3 sigma = {3 * fb['sigma_kg']:.1f} kg"
        elif d.advisory_type == "HEALTH_MODEL_INDICATION":
            outside = []
            for e in ev:
                nk = nominal_key_of.get(e.get("source_id", ""))
                if nk and isinstance(e.get("value"), (int, float)):
                    lo, hi = _IND_RANGES[nk]
                    if not lo <= e["value"] <= hi:
                        outside.append(e["source_id"])
            res = "CONFIRMED" if outside else "NOT_CONFIRMED"
            detail = ("rule check finds out-of-range evidence: " + ", ".join(outside)) if outside else \
                "model-only indication; no evidence value outside laboratory range"
    except Exception as exc:  # evidence malformed
        res = "INSUFFICIENT_EVIDENCE"
        detail = f"checker could not evaluate evidence: {type(exc).__name__}"
    return {"result": res, "checker": CHECKER_ID, "checker_version": CHECKER_VERSION, "detail": detail}
