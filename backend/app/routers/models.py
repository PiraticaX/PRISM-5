"""AI/ML model registry with a controlled improvement loop (no online self-modification)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import ApprovalRecord, ModelEvaluation, ModelRegistry, ModelVersion, TrainingDataset
from ..services import models_registry as mr
from ._common import row

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("")
def registry(p: Principal = Depends(require("model.view")), db: Session = Depends(get_db)):
    out = []
    for m in db.execute(select(ModelRegistry)).scalars():
        d = row(m)
        d["versions"] = [row(v) for v in db.execute(select(ModelVersion).where(ModelVersion.model_id == m.id)
                                                    .order_by(ModelVersion.created_at)).scalars()]
        out.append(d)
    return {"models": out, "evaluation_gate": mr.EVAL_GATE,
            "policy": "Models never update themselves online. Candidates require an accepted training dataset, an independent evaluation "
                      "dataset, a passing evaluation gate, reviewer approval (not the creator) and an explicit audited activation."}


@router.get("/training-datasets")
def tds(p: Principal = Depends(require("model.view")), db: Session = Depends(get_db)):
    return [row(t) for t in db.execute(select(TrainingDataset).order_by(TrainingDataset.created_at.desc())).scalars()]


class TDIn(BaseModel):
    source: str = Field(pattern="^(generator|recordings)$")
    purpose: str = Field(default="training", pattern="^(training|evaluation)$")
    seed: int = Field(default=1, ge=0, le=2**31 - 1)
    episodes: int = Field(default=24, ge=4, le=200)
    experiment_ids: list[str] = []


@router.post("/training-datasets")
def build_td(body: TDIn, p: Principal = Depends(require("model.train")), db: Session = Depends(get_db)):
    return row(mr.build_training_dataset(db, p, body.source, body.seed, body.episodes, body.experiment_ids, purpose=body.purpose))


class DecisionIn(BaseModel):
    decision: str
    reason: str = Field(default="", max_length=2000)


@router.post("/training-datasets/{did}/review")
def review_td(did: str, body: DecisionIn, p: Principal = Depends(require("model.approve", "model.evaluate", any_of=True)),
              db: Session = Depends(get_db)):
    return row(mr.review_dataset(db, p, did, body.decision, body.reason))


class CandidateIn(BaseModel):
    architecture: str
    training_dataset_id: str
    seed: int = Field(default=0, ge=0, le=2**31 - 1)


@router.post("/versions")
def candidate(body: CandidateIn, p: Principal = Depends(require("model.train")), db: Session = Depends(get_db)):
    return row(mr.register_candidate(db, p, body.architecture, body.training_dataset_id, body.seed))


class EvalIn(BaseModel):
    evaluation_dataset_id: str


@router.post("/versions/{vid}/evaluate")
def evaluate(vid: str, body: EvalIn, p: Principal = Depends(require("model.evaluate")), db: Session = Depends(get_db)):
    return row(mr.evaluate_version(db, p, vid, body.evaluation_dataset_id))


@router.get("/versions/{vid}")
def version(vid: str, p: Principal = Depends(require("model.view")), db: Session = Depends(get_db)):
    v = db.get(ModelVersion, vid)
    if v is None:
        raise ApiError(404, "NOT_FOUND", "Model version not found")
    d = row(v)
    d["evaluations"] = [row(e) for e in db.execute(select(ModelEvaluation).where(ModelEvaluation.model_version_id == vid)
                                                   .order_by(ModelEvaluation.executed_at.desc())).scalars()]
    d["approvals"] = [row(a) for a in db.execute(select(ApprovalRecord).where(ApprovalRecord.subject_id == vid)
                                                 .order_by(ApprovalRecord.created_at)).scalars()]
    return d


class FindingsIn(BaseModel):
    findings: str = Field(default="", max_length=4000)


@router.post("/versions/{vid}/request-approval")
def request_approval(vid: str, body: FindingsIn, p: Principal = Depends(require("model.evaluate")), db: Session = Depends(get_db)):
    return row(mr.request_approval(db, p, vid, body.findings))


@router.post("/versions/{vid}/decision")
def decide(vid: str, body: DecisionIn, p: Principal = Depends(require("model.approve")), db: Session = Depends(get_db)):
    return row(mr.decide(db, p, vid, body.decision, body.reason))


class ActivateIn(BaseModel):
    rollback: bool = False


@router.post("/versions/{vid}/activate")
def activate(vid: str, body: ActivateIn, p: Principal = Depends(require("model.activate")), db: Session = Depends(get_db)):
    return row(mr.activate(db, p, vid, body.rollback))


@router.post("/deactivate")
def deactivate(p: Principal = Depends(require("model.activate")), db: Session = Depends(get_db)):
    mr.deactivate(db, p)
    return {"ok": True, "active": None}


@router.post("/versions/{vid}/archive")
def archive(vid: str, p: Principal = Depends(require("model.activate")), db: Session = Depends(get_db)):
    return row(mr.archive(db, p, vid))
