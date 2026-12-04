"""PRISM-TRUST Electronic Co-Pilot (E-COP): deterministic, evidence-grounded laboratory assistant.

This is NOT a generative model. It classifies the question into an approved intent (keyword
rules), resolves entities (source IDs, instruments, receipt IDs) and answers only from
pilot-visible runtime state, recorded receipts and events. Every statement is typed as FACT,
ESTIMATE, PREDICTION, UNCERTAINTY or UNAVAILABLE and cites evidence. It never reads hidden truth,
never invents values and never issues commands.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from ..models import DecisionReceipt, ExperimentEvent
from ..simulation.model import NOMINAL_RANGES
from ..simulation.sources import SOURCE_INDEX
from ..simulation.validation import VALIDITY_STATES

MODEL_ID = "prism-ecop-rules"
MODEL_VERSION = "1.0.0"

APPROVED_QUESTIONS = [
    {"intent": "what_changed", "text": "What changed?"},
    {"intent": "why_degraded", "text": "Why is this sensor degraded?"},
    {"intent": "reliability", "text": "How reliable is this information?"},
    {"intent": "unavailable", "text": "Which information is unavailable?"},
    {"intent": "why_advisory", "text": "Why was this advisory issued?"},
    {"intent": "warning_meaning", "text": "What does this warning mean?"},
    {"intent": "system_health", "text": "Show system health"},
    {"intent": "evidence", "text": "Show supporting evidence"},
    {"intent": "rejected", "text": "Which records were rejected?"},
    {"intent": "value_source", "text": "What is the source of this value?"},
    {"intent": "which_model", "text": "Which model generated this result?"},
    {"intent": "is_current", "text": "Is this observation current?"},
    {"intent": "inconsistent", "text": "Which subsystem is reporting inconsistent information?"},
    {"intent": "missing_info", "text": "What information is missing?"},
]

INTENT_RULES = [
    ("inconsistent", r"inconsisten|conflict|disagree"),
    ("rejected", r"reject|quarantin|invalid record"),
    ("why_advisory", r"why .*advisory|why .*issued|why .*receipt|why .*warning issued"),
    ("warning_meaning", r"what does .*mean|meaning|what is (valid|degraded|stale|missing|invalid|conflicting|uncalibrated|unknown|estimated|predicted)"),
    ("unavailable", r"unavailable|which information|not available"),
    ("missing_info", r"missing information|what .*missing"),
    ("why_degraded", r"why .*(degraded|stale|missing|unavailable|uncalibrated)"),
    ("reliability", r"reliab|confiden|uncertain|trust"),
    ("is_current", r"current|fresh|up to date|how old|age"),
    ("value_source", r"source of|where .*come|origin|provenance"),
    ("which_model", r"which model|model generated|model version"),
    ("evidence", r"evidence|support"),
    ("system_health", r"health|system status|subsystem"),
    ("what_changed", r"chang|what happened|recent"),
]

INSTRUMENT_WORDS = {"airspeed": "IAS", "speed": "IAS", "ias": "IAS", "altitude": "ALT", "alt": "ALT", "vertical speed": "VS",
                    "pitch": "PITCH", "roll": "ROLL", "bank": "ROLL", "heading": "HDG", "mach": "MACH"}
SUBSYSTEM_WORDS = {"hydraulic": "hydraulic", "engine": "engine", "fuel": "fuel", "electrical": "electrical", "structur": "structural",
                   "environment": "environment"}

VALIDITY_MEANING = {
    "VALID": "passed all applicable laboratory validation checks.",
    "DEGRADED": "available with known limitations (for example single remaining source or out-of-order delivery).",
    "STALE": "older than the approved freshness criterion for that source.",
    "MISSING": "an expected observation was not received; it is shown UNAVAILABLE, never as zero.",
    "INVALID": "failed validation (schema, authentication, duplicate or range) and was rejected and quarantined.",
    "CONFLICTING": "inconsistent with another independent measurement of the same quantity.",
    "UNCALIBRATED": "calibration information is missing, invalid or expired.",
    "UNKNOWN": "validity has not yet been established.",
    "ESTIMATED": "produced by an approved estimation process, not measured directly.",
    "PREDICTED": "model-generated projection of a future or missing state, not measured.",
}


def classify(q: str) -> str:
    ql = q.lower()
    for intent, pat in INTENT_RULES:
        if re.search(pat, ql):
            return intent
    return "unsupported"


def _entities(q: str, frame: dict[str, Any] | None) -> dict[str, Any]:
    ents: dict[str, Any] = {"sources": [], "instruments": [], "receipts": [], "subsystems": [], "states": []}
    for sid in SOURCE_INDEX:
        if sid.lower() in q.lower():
            ents["sources"].append(sid)
    ents["receipts"] = re.findall(r"DR-\d{6}", q.upper())
    ql = q.lower()
    for w, ins in INSTRUMENT_WORDS.items():
        if re.search(r"\b" + re.escape(w) + r"\b", ql) and ins not in ents["instruments"]:
            ents["instruments"].append(ins)
    for w, s in SUBSYSTEM_WORDS.items():
        if w in ql:
            ents["subsystems"].append(s)
    for st in VALIDITY_STATES:
        if st.lower() in ql:
            ents["states"].append(st)
    return ents


def _st(kind: str, text: str, evidence: list[str] | None = None) -> dict[str, Any]:
    return {"kind": kind, "text": text, "evidence": evidence or []}


def answer(db: Session, question: str, frame: dict[str, Any] | None, experiment_id: str | None) -> dict[str, Any]:
    intent = classify(question)
    ents = _entities(question, frame)
    S: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    limitations = ["Answers are derived only from pilot-visible laboratory evidence of the fictional GRAM-1 simulation.",
                   "E-COP does not issue commands and does not have access to simulation reference truth."]
    if frame is None:
        S.append(_st("UNAVAILABLE", "No live or recorded experiment state is available, so no evidence can be cited."))
        return _wrap(question, intent, ents, S, cards, limitations)
    t = frame["sim_time_s"]
    sources = {s["id"]: s for s in frame["sources"]}
    ins = frame["instruments"]
    pilot_events = [e for e in frame.get("_recent_events", []) if e.get("pilot_visible", True)]

    def src_line(sid):
        s = sources.get(sid)
        if not s:
            return _st("UNAVAILABLE", f"{sid} is not enabled in this experiment.")
        if s["status"] == "MISSING":
            return _st("UNAVAILABLE", f"{sid} is MISSING since t={s['since_s']:.1f} s: no record within its freshness criterion "
                       f"{SOURCE_INDEX[sid].freshness_s:.2f} s.", [s["observation_id"]] if s.get("observation_id") else [])
        return _st("FACT", f"{sid} = {s['value']:.3f} {s['unit']} ({s['status']}), age {s['age_s']:.2f} s at t={t:.1f} s.",
                   [s["observation_id"]])

    if intent == "what_changed":
        evs = pilot_events[-12:]
        if not evs:
            S.append(_st("FACT", "No pilot-visible state changes were recorded in the recent window."))
        for e in evs:
            S.append(_st("FACT", f"t={e['sim_time_s']:.1f} s [{e['layer']}] {e['message']}"))
    elif intent in ("why_degraded", "is_current", "value_source"):
        targets = ents["sources"] or [x for i in ents["instruments"] for x in (ins.get(i, {}).get("sources") or [ins.get(i, {}).get("source_id")]) if x]
        if not targets:
            bad = [sid for sid, s in sources.items() if s["status"] not in ("VALID",)]
            targets = bad[:6]
            if not targets:
                S.append(_st("FACT", "All registered sources are currently VALID; name a source (e.g. HYD-A.P1) or instrument for detail."))
        for sid in targets:
            S.append(src_line(sid))
            s = sources.get(sid)
            sd = SOURCE_INDEX.get(sid)
            if s and sd:
                if intent == "why_degraded" and s["status"] != "VALID":
                    S.append(_st("FACT", f"{s['status']} means the observation is {VALIDITY_MEANING.get(s['status'], '')}"))
                    rel = [e for e in pilot_events if e.get("data", {}).get("source_id") == sid or sid in e["message"]][-3:]
                    for e in rel:
                        S.append(_st("FACT", f"Related event at t={e['sim_time_s']:.1f} s: {e['message']}"))
                if intent == "value_source":
                    S.append(_st("FACT", f"{sid} is a {'MEASURED host' if sd.source_type == 'measured-host' else 'SIMULATED (synthetic)'} "
                                 f"observation from node {sd.node}, schema 1.0, calibration {sd.calibration_reference}, "
                                 f"generator noise sigma {sd.sigma} {sd.unit}."))
                if intent == "is_current" and s.get("age_s") is not None:
                    cur = s["age_s"] <= sd.freshness_s
                    S.append(_st("FACT", f"Age {s['age_s']:.2f} s vs freshness criterion {sd.freshness_s:.2f} s: {'current' if cur else 'NOT current'}."))
        for i in ents["instruments"]:
            v = ins.get(i)
            if v and v.get("data_type") == "DERIVED":
                S.append(_st("FACT", f"Displayed {i} is DERIVED: mean of {', '.join(v['sources'])} ({v['validity']}).", v.get("observation_ids")))
    elif intent == "reliability":
        names = ents["instruments"] or ["IAS", "ALT", "PITCH", "ROLL", "HDG"]
        for i in names:
            v = ins.get(i)
            if not v:
                continue
            if v["value"] is None:
                S.append(_st("UNAVAILABLE", f"{i}: UNAVAILABLE ({v['validity']}); no current measurement."))
                continue
            sig = [SOURCE_INDEX[s].sigma for s in v.get("sources", []) if s in SOURCE_INDEX]
            S.append(_st("FACT", f"{i} = {v['value']:.1f} {v['unit']} status {v['validity']} from {len(v.get('sources', []))} source(s).",
                         v.get("observation_ids")))
            if sig and v["validity"] in ("VALID", "DEGRADED"):
                comb = (sum(1 / (x * x) for x in sig)) ** -0.5 if v.get("data_type") == "DERIVED" else sig[0]
                S.append(_st("UNCERTAINTY", f"{i} generator noise: combined 1-sigma approximately {comb:.2f} {v['unit']} "
                             "(declared synthetic sensor model; not a calibrated operational confidence)."))
            elif v["validity"] == "CONFLICTING":
                S.append(_st("UNCERTAINTY", f"{i}: sources disagree beyond tolerance; reliability cannot be established."))
    elif intent in ("unavailable", "missing_info"):
        miss = [sid for sid, s in sources.items() if s["status"] in ("MISSING", "UNKNOWN")]
        unav = [i for i, v in ins.items() if v.get("value") is None]
        if not miss and not unav:
            S.append(_st("FACT", "No registered source or primary instrument is currently unavailable."))
        for sid in miss:
            S.append(src_line(sid))
        for i in unav:
            S.append(_st("UNAVAILABLE", f"Instrument {i} is UNAVAILABLE ({ins[i]['validity']})."))
        for a in frame.get("advisories", []):
            for m in a.get("missing_information", []):
                S.append(_st("UNAVAILABLE", f"{a['receipt_id']}: {m}"))
        if frame.get("fuel", {}).get("total", {}).get("value") is None:
            S.append(_st("UNAVAILABLE", "Total fuel cannot be computed: " + frame["fuel"]["total"].get("reason", "")))
    elif intent in ("why_advisory", "evidence", "which_model"):
        rids = ents["receipts"] or [a["receipt_id"] for a in frame.get("advisories", [])][:3]
        if not rids and experiment_id:
            last = db.query(DecisionReceipt).filter(DecisionReceipt.experiment_id == experiment_id).order_by(DecisionReceipt.seq.desc()).first()
            rids = [last.receipt_id] if last else []
        if not rids:
            S.append(_st("FACT", "No advisory has been issued in this experiment, so there is no advisory evidence to show."))
        for rid in rids:
            r = db.query(DecisionReceipt).filter(DecisionReceipt.receipt_id == rid).one_or_none()
            if r is None:
                live = next((a for a in frame.get("advisories", []) if a["receipt_id"] == rid), None)
                if live is None:
                    S.append(_st("UNAVAILABLE", f"Receipt {rid} not found."))
                    continue
                S.append(_st("FACT", f"{rid}: {live['title']} — {live['explanation']}", live.get("evidence_ids")))
                continue
            cards.append({"receipt_id": r.receipt_id, "title": r.title, "severity": r.severity, "category": r.advisory_category,
                          "model": f"{r.model_id} {r.model_version}", "independent_validation": r.independent_validation,
                          "review_status": r.review_status})
            if intent == "which_model":
                S.append(_st("FACT", f"{rid} was generated by {r.model_id} version {r.model_version}; independently checked by "
                             f"{r.independent_validation.get('checker')} {r.independent_validation.get('checker_version')}."))
                continue
            S.append(_st("FACT", f"{rid} ({r.advisory_type}) at t={r.sim_time_s:.1f} s: {r.explanation}", r.evidence_ids))
            for o in r.observations[:6]:
                if o and o.get("source_id") and o.get("value") is not None:
                    S.append(_st("FACT", f"Evidence {o.get('observation_id', o.get('derived', ''))}: {o['source_id']} = {o['value']} "
                                 f"{o.get('unit', '')} ({o.get('validity', '')}).", [o.get("observation_id")] if o.get("observation_id") else []))
            for m in r.missing_information:
                S.append(_st("UNAVAILABLE", m))
            S.append(_st("UNCERTAINTY", r.uncertainty))
            iv = r.independent_validation
            S.append(_st("FACT", f"Independent check: {iv.get('result')} ({iv.get('detail')})."))
        if intent == "which_model" and not rids:
            hmod = frame.get("health_model", {})
            S.append(_st("FACT", f"Simulation model {frame['model']['id']} {frame['model']['version']}; advisory rules prism-advisory-rules 1.0.0; "
                         f"health research model: {hmod.get('model_id', 'none active')} {hmod.get('version', '')}."))
    elif intent == "warning_meaning":
        states = ents["states"] or ["VALID", "DEGRADED", "STALE", "MISSING", "INVALID", "CONFLICTING"]
        for st in states:
            S.append(_st("FACT", f"{st}: the information is {VALIDITY_MEANING[st]}"))
        for a in frame.get("advisories", [])[:3]:
            S.append(_st("FACT", f"Active advisory {a['receipt_id']} ({a['advisory_type']}): {a['explanation']}", a.get("evidence_ids")))
    elif intent == "inconsistent":
        conf = frame["quality"].get("conflicts", [])
        if not conf:
            S.append(_st("FACT", "No redundant measurement group is currently flagged CONFLICTING."))
        for g in conf:
            members = [sid for sid in sources if SOURCE_INDEX[sid].redundancy_group == g]
            S.append(_st("FACT", f"Group {g} ({SOURCE_INDEX[members[0]].subsystem}) is CONFLICTING:"))
            for sid in members:
                S.append(src_line(sid))
            S.append(_st("UNCERTAINTY", "Which source is correct cannot be determined from the available evidence."))
    elif intent == "system_health":
        subs = frame["subsystems"]
        groups = ents["subsystems"] or ["engine", "hydraulic", "electrical", "fuel", "structural"]
        for sid, v in subs.items():
            sd = SOURCE_INDEX.get(sid)
            if not sd or sd.subsystem not in groups:
                continue
            if v["value"] is None:
                S.append(_st("UNAVAILABLE", f"{sid}: UNAVAILABLE ({v['validity']})."))
                continue
            rng = ""
            if sd.nominal_key:
                lo, hi, _u = NOMINAL_RANGES[sd.nominal_key]
                inside = lo <= v["value"] <= hi
                rng = f"; laboratory reference range [{lo}, {hi}] {'inside' if inside else 'OUTSIDE'}"
            S.append(_st("FACT", f"{sid} = {v['value']:.2f} {v['unit']} ({v['validity']}){rng}.", [v.get("observation_id")]))
        hm = frame.get("health_model", {})
        if hm.get("probability") is not None:
            S.append(_st("PREDICTION", f"Research health model {hm['model_id']} v{hm['version']} anomaly score {hm['probability']:.2f} "
                         "(research score; not a validated condition assessment)."))
        else:
            S.append(_st("UNAVAILABLE", "No approved research health model is active, so no model-based health score is available."))
        fb = frame.get("fuel", {}).get("endurance")
        if fb and fb.get("value") is not None:
            S.append(_st("ESTIMATE", f"Estimated endurance above laboratory reserve: {fb['value']:.0f} min ({fb['basis']})."))
    elif intent == "rejected":
        if experiment_id:
            from ..models import ObservationMetadata
            rows = (db.query(ObservationMetadata).filter(ObservationMetadata.experiment_id == experiment_id,
                                                         ObservationMetadata.accepted.is_(False))
                    .order_by(ObservationMetadata.created_at.desc()).limit(10).all())
            q = frame["quality"]
            S.append(_st("FACT", f"{q['rejected']} of {q['received']} records rejected so far ({q['duplicate']} duplicate, "
                         f"{q['auth_failures']} authentication failures)."))
            for r in rows:
                S.append(_st("FACT", f"{r.observation_id} from {r.source_id} rejected: {', '.join(r.rejection_reasons)}.", [r.observation_id]))
    else:
        S.append(_st("UNAVAILABLE", "This question is outside the approved E-COP question set. Approved questions: " +
                     "; ".join(q["text"] for q in APPROVED_QUESTIONS)))
    if not S:
        S.append(_st("UNAVAILABLE", "Insufficient evidence to answer this question."))
    return _wrap(question, intent, ents, S, cards, limitations, t)


def _wrap(q, intent, ents, S, cards, limitations, t=None):
    ev = sorted({e for s in S for e in s["evidence"] if e})
    return {"question": q, "intent": intent, "entities": ents, "statements": S, "advisory_cards": cards, "evidence_ids": ev,
            "model": {"id": MODEL_ID, "version": MODEL_VERSION, "type": "deterministic rule-based (no generative AI)"},
            "limitations": limitations, "sim_time_s": t,
            "confidence_statement": "Statements are labelled FACT / ESTIMATE / PREDICTION / UNCERTAINTY / UNAVAILABLE; "
                                    "no numerical confidence is asserted beyond declared sensor-noise models."}
