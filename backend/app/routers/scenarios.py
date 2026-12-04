"""Scenario explorer: scenarios, immutable revisions, validation, approval, reference metadata."""
from __future__ import annotations

import copy
from typing import Any

import numpy as np
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import FaultTestCase, Scenario, ScenarioVersion, Workspace, WorkspaceMember, utcnow
from ..services.experiments import config_hash
from ..simulation import terrain
from ..simulation.model import PRECIPITATION_LEVELS, SUBSYSTEM_CONDITIONS, TURBULENCE_LEVELS
from ..simulation.scenario_defaults import ENV_LIMITS, default_config, validate_config
from ..simulation.sources import NODES, REDUNDANCY_GROUPS, SOURCES
from ._common import row

router = APIRouter(prefix="/api", tags=["scenarios"])


def version_dict(v: ScenarioVersion, include_config: bool = True) -> dict[str, Any]:
    d = row(v)
    if not include_config:
        d.pop("config", None)
    return d


def scenario_dict(db: Session, s: Scenario) -> dict[str, Any]:
    d = row(s)
    d["versions"] = [version_dict(v, False) for v in s.versions]
    d["latest_approved"] = next((v.id for v in reversed(s.versions) if v.status == "approved"), None)
    return d


def _member(db: Session, p: Principal, ws: str) -> None:
    if p.role == "admin":
        return
    if db.get(WorkspaceMember, (ws, p.id)) is None:
        raise ApiError(403, "NOT_A_MEMBER", "You are not a member of this workspace.")


@router.get("/scenarios/meta")
def meta(p: Principal = Depends(require("scenario.view"))):
    return {"default_config": default_config(), "environment_limits": ENV_LIMITS, "turbulence_levels": sorted(TURBULENCE_LEVELS),
            "precipitation_levels": sorted(PRECIPITATION_LEVELS),
            "terrains": [terrain.describe(t) for t in terrain.TERRAINS],
            "subsystem_conditions": [{"kind": k, **v} for k, v in SUBSYSTEM_CONDITIONS.items()] if p.can("truth.view") else [],
            "sources": [{"id": s.id, "display_name": s.display_name, "family": s.family, "subsystem": s.subsystem, "node": s.node,
                         "rate_hz": s.rate_hz, "unit": s.unit, "redundancy_group": s.redundancy_group, "critical": s.critical,
                         "source_type": s.source_type, "plausible": s.plausible} for s in SOURCES],
            "nodes": sorted(NODES), "redundancy_groups": REDUNDANCY_GROUPS}


@router.get("/fault-cases")
def fault_cases(p: Principal = Depends(require("scenario.view")), db: Session = Depends(get_db)):
    return [row(f) for f in db.execute(select(FaultTestCase).order_by(FaultTestCase.id)).scalars()]


@router.get("/terrain/{tid}/heightmap")
def heightmap(tid: str, p: Principal = Depends(require("cockpit.view", "scenario.view", any_of=True))):
    if tid not in terrain.TERRAINS:
        raise ApiError(404, "NOT_FOUND", "Unknown terrain")
    hm = terrain.heightmap(tid).astype(np.float32)
    return Response(content=hm.tobytes(), media_type="application/octet-stream",
                    headers={"X-Grid": str(terrain.GRID), "X-Extent-M": str(terrain.EXTENT_M), "Cache-Control": "max-age=3600",
                             "X-Classification": "FICTIONAL-SYNTHETIC"})


@router.get("/scenarios")
def scenarios(workspace_id: str | None = None, p: Principal = Depends(require("scenario.view")), db: Session = Depends(get_db)):
    q = select(Scenario).where(Scenario.archived.is_(False)).order_by(Scenario.id)
    if workspace_id:
        q = q.where(Scenario.workspace_id == workspace_id)
    if p.role != "admin":
        wss = [m.workspace_id for m in db.query(WorkspaceMember).filter_by(user_id=p.id).all()]
        q = q.where(Scenario.workspace_id.in_(wss))
    return [scenario_dict(db, s) for s in db.execute(q).scalars()]


@router.get("/scenarios/{sid}")
def scenario(sid: str, p: Principal = Depends(require("scenario.view")), db: Session = Depends(get_db)):
    s = db.get(Scenario, sid)
    if s is None:
        raise ApiError(404, "NOT_FOUND", "Scenario not found")
    _member(db, p, s.workspace_id)
    return scenario_dict(db, s)


@router.get("/scenario-versions/{vid}")
def scenario_version(vid: str, p: Principal = Depends(require("scenario.view")), db: Session = Depends(get_db)):
    v = db.get(ScenarioVersion, vid)
    if v is None:
        raise ApiError(404, "NOT_FOUND", "Scenario version not found")
    d = version_dict(v)
    if not p.can("truth.view"):
        cfg = copy.deepcopy(d["config"])
        cfg["subsystem_conditions"] = "RESTRICTED"
        cfg["planned_faults"] = "RESTRICTED"
        d["config"] = cfg
    return d


class ScenarioIn(BaseModel):
    name: str = Field(min_length=3, max_length=128)
    description: str = Field(default="", max_length=2000)
    workspace_id: str
    base_version_id: str | None = None


class VersionIn(BaseModel):
    config: dict[str, Any]
    parent_version_id: str | None = None


@router.post("/scenarios")
def create_scenario(body: ScenarioIn, p: Principal = Depends(require("scenario.edit")), db: Session = Depends(get_db)):
    if db.get(Workspace, body.workspace_id) is None:
        raise ApiError(422, "UNKNOWN_WORKSPACE", "Workspace not found")
    _member(db, p, body.workspace_id)
    if body.base_version_id:
        base = db.get(ScenarioVersion, body.base_version_id)
        if base is None:
            raise ApiError(404, "NOT_FOUND", "Base version not found")
        cfg = copy.deepcopy(base.config)
    else:
        cfg = default_config()
    s = Scenario(name=body.name, description=body.description, workspace_id=body.workspace_id, author_id=p.id)
    db.add(s)
    db.flush()
    rep = validate_config(cfg)
    v = ScenarioVersion(id=f"{s.id}-R1", scenario_id=s.id, revision=1, parent_version_id=body.base_version_id, status="draft",
                        config=cfg, config_hash=config_hash(cfg), validation_report=rep, author_id=p.id)
    db.add(v)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="scenario.created", resource_type="scenario", resource_id=s.id,
                 correlation_id=p.correlation_id, workspace_id=s.workspace_id, detail={"base": body.base_version_id}, commit=False)
    db.commit()
    return scenario_dict(db, s)


@router.post("/scenarios/{sid}/versions")
def new_version(sid: str, body: VersionIn, p: Principal = Depends(require("scenario.edit")), db: Session = Depends(get_db)):
    s = db.get(Scenario, sid)
    if s is None:
        raise ApiError(404, "NOT_FOUND", "Scenario not found")
    _member(db, p, s.workspace_id)
    rev = max((v.revision for v in s.versions), default=0) + 1
    rep = validate_config(body.config)  # stored as-is: invalid configurations are reported, never repaired
    v = ScenarioVersion(id=f"{s.id}-R{rev}", scenario_id=s.id, revision=rev, parent_version_id=body.parent_version_id, status="draft",
                        config=body.config, config_hash=config_hash(body.config), validation_report=rep, author_id=p.id)
    db.add(v)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="scenario.version_created", resource_type="scenario_version",
                 resource_id=v.id, correlation_id=p.correlation_id, detail={"valid": rep["valid"], "errors": rep["errors"][:10]}, commit=False)
    db.commit()
    return version_dict(v)


@router.post("/scenario-versions/{vid}/validate")
def validate_version(vid: str, p: Principal = Depends(require("scenario.edit")), db: Session = Depends(get_db)):
    v = db.get(ScenarioVersion, vid)
    if v is None:
        raise ApiError(404, "NOT_FOUND", "Scenario version not found")
    rep = validate_config(v.config)
    v.validation_report = rep
    if v.status == "draft" and rep["valid"]:
        v.status = "validated"
    audit.record(db, actor_id=p.id, actor_role=p.role, action="scenario.validated", resource_type="scenario_version", resource_id=v.id,
                 outcome="success" if rep["valid"] else "failure", correlation_id=p.correlation_id, detail={"errors": rep["errors"][:10]},
                 commit=False)
    db.commit()
    return version_dict(v, False) | {"validation_report": rep}


class Decision(BaseModel):
    reason: str = Field(default="", max_length=2000)


@router.post("/scenario-versions/{vid}/approve")
def approve_version(vid: str, body: Decision, p: Principal = Depends(require("scenario.approve")), db: Session = Depends(get_db)):
    v = db.get(ScenarioVersion, vid)
    if v is None:
        raise ApiError(404, "NOT_FOUND", "Scenario version not found")
    if v.status != "validated":
        raise ApiError(409, "NOT_VALIDATED", "Only validated scenario versions can be approved.")
    if v.author_id == p.id:
        raise ApiError(403, "SEPARATION_OF_DUTIES", "Authors cannot approve their own scenario revision.")
    v.status, v.approved_by, v.approved_at = "approved", p.id, utcnow()
    audit.record(db, actor_id=p.id, actor_role=p.role, action="scenario.approved", resource_type="scenario_version", resource_id=v.id,
                 correlation_id=p.correlation_id, detail={"reason": body.reason}, commit=False)
    db.commit()
    return version_dict(v, False)
