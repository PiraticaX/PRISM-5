"""Sensor catalogue, synthetic data laboratory (datasets) and data inspector support."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import DataArtifact, DataSource, Dataset, ValidationResult
from ..services import datasets as ds
from ..simulation.validation import VALIDITY_STATES
from ..synthetic import fixtures as fx
from ._common import row

router = APIRouter(prefix="/api/data", tags=["data"])


@router.get("/catalogue")
def catalogue(kind: str | None = None, p: Principal = Depends(require("data.view")), db: Session = Depends(get_db)):
    q = select(DataSource).order_by(DataSource.id)
    if kind == "categories":
        q = q.where(DataSource.family == "msdf-category")
    elif kind == "sources":
        q = q.where(DataSource.family != "msdf-category")
    items = [row(s) for s in db.execute(q).scalars()]
    counts: dict[str, int] = {}
    for s in items:
        if s["family"] == "msdf-category":
            counts[s["implementation_status"]] = counts.get(s["implementation_status"], 0) + 1
    return {"items": items, "category_status_counts": counts,
            "note": "35 provisional MSDF categories: names reconstructed from FDD group counts; original §4 inventory not supplied."}


@router.get("/validity-states")
def validity_states(p: Principal = Depends(require("data.view"))):
    return VALIDITY_STATES


@router.get("/fixture-families")
def families(p: Principal = Depends(require("data.view"))):
    return [{"family": k, **{kk: v for kk, v in spec.items() if kk != "magic"}} for k, spec in fx.FAMILIES.items()]


class GenIn(BaseModel):
    family: str
    seed: int = Field(ge=0, le=2**31 - 1)
    duration_s: float = Field(ge=1, le=3600)
    missing_rate: float = Field(default=0.0, ge=0, le=0.5)
    invalid_rate: float = Field(default=0.0, ge=0, le=0.5)
    params: dict[str, Any] = {}
    name: str | None = Field(default=None, max_length=160)


@router.get("/datasets")
def list_datasets(p: Principal = Depends(require("data.view")), db: Session = Depends(get_db)):
    return [ds.dataset_dict(d) for d in ds.list_datasets(db)]


@router.post("/datasets")
def generate(body: GenIn, p: Principal = Depends(require("dataset.register")), db: Session = Depends(get_db)):
    return ds.dataset_dict(ds.generate(db, p, body.family, body.seed, body.duration_s, body.missing_rate, body.invalid_rate,
                                       body.params, body.name), include_manifest=True)


@router.get("/datasets/{did}")
def get_dataset(did: str, p: Principal = Depends(require("data.view")), db: Session = Depends(get_db)):
    d = db.get(Dataset, did)
    if d is None:
        raise ApiError(404, "NOT_FOUND", "Dataset not found")
    out = ds.dataset_dict(d, include_manifest=True)
    out["validation_history"] = [row(v) for v in db.execute(select(ValidationResult).where(ValidationResult.subject_id == did)
                                                            .order_by(ValidationResult.id.desc()).limit(100)).scalars()]
    return out


@router.post("/datasets/{did}/validate")
def validate(did: str, p: Principal = Depends(require("validation.run", "dataset.register", any_of=True)), db: Session = Depends(get_db)):
    return ds.validate(db, p, did)


class ApproveIn(BaseModel):
    decision: str
    reason: str = Field(default="", max_length=2000)


@router.post("/datasets/{did}/decision")
def decide(did: str, body: ApproveIn, p: Principal = Depends(require("dataset.approve")), db: Session = Depends(get_db)):
    return ds.dataset_dict(ds.approve(db, p, did, body.decision, body.reason))


@router.get("/datasets/{did}/statistics")
def stats(did: str, p: Principal = Depends(require("data.view")), db: Session = Depends(get_db)):
    return ds.statistics(db, did, include_reference=p.can("truth.view"))


@router.get("/datasets/{did}/export")
def export(did: str, include_reference: bool = False, p: Principal = Depends(require("dataset.export")), db: Session = Depends(get_db)):
    if include_reference and not p.can("truth.view"):
        raise ApiError(403, "FORBIDDEN", "Exporting reference truth requires truth.view.")
    data = ds.export_zip(db, p, did, include_reference)
    return Response(content=data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{did}.zip"'})


@router.get("/artifacts")
def artifacts(kind: str | None = None, experiment_id: str | None = None, limit: int = 200, p: Principal = Depends(require("data.view")),
              db: Session = Depends(get_db)):
    q = select(DataArtifact).order_by(DataArtifact.created_at.desc()).limit(min(limit, 1000))
    if kind:
        q = q.where(DataArtifact.kind == kind)
    if experiment_id:
        q = q.where(DataArtifact.experiment_id == experiment_id)
    return [row(a) for a in db.execute(q).scalars()]
