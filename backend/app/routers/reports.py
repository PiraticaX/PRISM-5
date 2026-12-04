"""Reports: signed evidence packages, download, offline verification."""
from __future__ import annotations

from fastapi import APIRouter, Depends, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import ReportRegistry
from ..services import reports as rs

router = APIRouter(prefix="/api/reports", tags=["reports"])


class GenIn(BaseModel):
    experiment_id: str


@router.get("")
def list_reports(p: Principal = Depends(require("report.view", "report.generate", any_of=True)), db: Session = Depends(get_db)):
    return [rs.report_dict(r, db) for r in db.execute(select(ReportRegistry).order_by(ReportRegistry.created_at.desc()).limit(200)).scalars()]


@router.post("/evidence-packages")
def generate(body: GenIn, p: Principal = Depends(require("report.generate")), db: Session = Depends(get_db)):
    return rs.report_dict(rs.build_evidence_package(db, p, body.experiment_id), db)


@router.get("/{rid}/download")
def download(rid: str, p: Principal = Depends(require("report.view", "report.generate", any_of=True)), db: Session = Depends(get_db)):
    r = db.get(ReportRegistry, rid)
    if r is None:
        raise ApiError(404, "NOT_FOUND", "Report not found")
    path = rs.package_path(db, r)
    if not path.exists():
        raise ApiError(410, "ARTIFACT_MISSING", "Report file missing from storage (integrity incident).")
    audit.record(db, actor_id=p.id, actor_role=p.role, action="report.downloaded", resource_type="report", resource_id=rid,
                 correlation_id=p.correlation_id)
    return FileResponse(path, media_type="application/zip", filename=path.name)


@router.post("/verify")
async def verify(file: UploadFile, p: Principal = Depends(require("report.view", "crypto.verify", any_of=True)), db: Session = Depends(get_db)):
    data = await file.read()
    if len(data) > 200 * 1024 * 1024:
        raise ApiError(413, "TOO_LARGE", "Package exceeds 200 MB.")
    r = rs.verify_package(db, data)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="report.verified", resource_type="evidence_package",
                 resource_id=r.get("experiment_id"), outcome="success" if r["outcome"] == "VALID" else "failure",
                 correlation_id=p.correlation_id, detail={"outcome": r["outcome"]})
    return r
