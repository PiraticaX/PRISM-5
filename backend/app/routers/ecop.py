"""PRISM-TRUST E-COP: deterministic evidence-based question answering and decision receipts."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import DecisionReceipt, EcopInteraction, Experiment, utcnow
from ..services import ecop
from ..services import experiments as svc
from ._common import filter_event, row

router = APIRouter(prefix="/api", tags=["trust"])


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    experiment_id: str | None = None


@router.get("/ecop/questions")
def questions(p: Principal = Depends(require("cockpit.view", "experiment.view", any_of=True))):
    return {"approved_questions": ecop.APPROVED_QUESTIONS, "model": {"id": ecop.MODEL_ID, "version": ecop.MODEL_VERSION},
            "note": "Free-text questions are mapped to approved intents; unmatched questions receive an explicit UNAVAILABLE answer."}


@router.post("/ecop/ask")
def ask(body: AskIn, p: Principal = Depends(require("cockpit.view", "experiment.view", any_of=True)), db: Session = Depends(get_db)):
    frame = None
    if body.experiment_id:
        if db.get(Experiment, body.experiment_id) is None:
            raise ApiError(404, "NOT_FOUND", "Experiment not found")
        rt = svc.runtime(body.experiment_id)
        if rt is not None:
            if rt.service_interrupted("ecop"):
                raise ApiError(503, "SERVICE_UNAVAILABLE", "E-COP service unavailable (laboratory service-interruption test active). "
                               "Instruments and validated data remain available.")
            frame = dict(rt.snapshot() or {})
            frame.pop("controller", None)  # E-COP never sees reference truth
            frame["_recent_events"] = [e for e in list(rt.events_buffer)[-80:] if filter_event(e, set())]
            svc.sink().flush(2)
    ans = ecop.answer(db, body.question, frame, body.experiment_id)
    it = EcopInteraction(experiment_id=body.experiment_id, user_id=p.id, question=body.question, intent=ans["intent"], answer=ans,
                         model_id=ecop.MODEL_ID, model_version=ecop.MODEL_VERSION, sim_time_s=ans.get("sim_time_s"))
    db.add(it)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="ecop.question", resource_type="ecop_interaction", resource_id=it.id,
                 experiment_id=body.experiment_id, correlation_id=p.correlation_id, detail={"intent": ans["intent"]}, commit=False)
    db.commit()
    return {"interaction_id": it.id, **ans}


@router.get("/ecop/history")
def history(experiment_id: str | None = None, p: Principal = Depends(require("cockpit.view", "experiment.view", any_of=True)),
            db: Session = Depends(get_db)):
    q = select(EcopInteraction).order_by(EcopInteraction.created_at.desc()).limit(50)
    if experiment_id:
        q = q.where(EcopInteraction.experiment_id == experiment_id)
    if not p.can("audit.view"):
        q = q.where(EcopInteraction.user_id == p.id)
    return [row(i) for i in db.execute(q).scalars()]


@router.get("/receipts")
def receipts(review_status: str | None = None, experiment_id: str | None = None, limit: int = 200,
             p: Principal = Depends(require("experiment.view")), db: Session = Depends(get_db)):
    q = select(DecisionReceipt).order_by(DecisionReceipt.seq.desc()).limit(min(limit, 1000))
    if review_status:
        q = q.where(DecisionReceipt.review_status == review_status)
    if experiment_id:
        q = q.where(DecisionReceipt.experiment_id == experiment_id)
    return [row(r) for r in db.execute(q).scalars()]


@router.get("/receipts/{rid}")
def receipt(rid: str, p: Principal = Depends(require("experiment.view", "cockpit.view", any_of=True)), db: Session = Depends(get_db)):
    r = db.query(DecisionReceipt).filter_by(receipt_id=rid).one_or_none()
    if r is None:
        raise ApiError(404, "NOT_FOUND", "Decision receipt not found")
    d = row(r)
    import hashlib
    import json
    body = {k: d[k] for k in ("receipt_id", "experiment_id", "sim_time_s", "advisory_category", "advisory_type", "severity", "title",
                              "subsystem", "observations", "evidence_ids", "missing_information", "data_quality_limitations",
                              "model_id", "model_version", "independent_validation", "explanation", "uncertainty")}
    if d.get("extensions") is not None:      # release 1.1 receipts also hash evidence class, assumptions, projection, options
        body["extensions"] = d["extensions"]
    recomputed = hashlib.sha384(json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    d["integrity"] = {"stored_hash": r.record_hash, "recomputed_hash": recomputed, "match": recomputed == r.record_hash,
                      "note": "Hash over the receipt's evidential content at issue time."}
    return d


class ReviewIn(BaseModel):
    decision: str
    comment: str = Field(default="", max_length=4000)


@router.post("/receipts/{rid}/review")
def review(rid: str, body: ReviewIn, p: Principal = Depends(require("receipt.review")), db: Session = Depends(get_db)):
    if body.decision not in ("accepted", "disputed", "needs_investigation"):
        raise ApiError(422, "INVALID_DECISION", "decision must be accepted, disputed or needs_investigation")
    r = db.query(DecisionReceipt).filter_by(receipt_id=rid).one_or_none()
    if r is None:
        raise ApiError(404, "NOT_FOUND", "Decision receipt not found")
    e = db.get(Experiment, r.experiment_id)
    if e and e.evidence_locked:
        raise ApiError(409, "EVIDENCE_LOCKED", "Experiment is archived; receipt reviews are locked.")
    r.review_status, r.reviewer_id, r.reviewed_at, r.review_comment = body.decision, p.id, utcnow(), body.comment
    audit.record(db, actor_id=p.id, actor_role=p.role, action="receipt.reviewed", resource_type="decision_receipt", resource_id=rid,
                 experiment_id=r.experiment_id, correlation_id=p.correlation_id, detail={"decision": body.decision}, commit=False)
    db.commit()
    return row(r)
