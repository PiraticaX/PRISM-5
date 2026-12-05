"""Experiments: lifecycle commands, live control, fault tests, events, observations, replay, WebSocket stream."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, rbac
from ..config import settings
from ..db import SessionLocal, get_db
from ..deps import Principal, require, resolve_token
from ..errors import ApiError
from ..models import (Bookmark, DecisionReceipt, Experiment, ExperimentEvent, FaultTestResult, ObservationMetadata, ScenarioVersion,
                      Workspace, WorkspaceMember, utcnow)
from ..services import experiments as svc
from ..services import sensor_data as sdata
from ..simulation.runtime import hub
from ..simulation.scenario_defaults import validate_environment
from ._common import filter_frame, idempotent_get, idempotent_put, row

router = APIRouter(prefix="/api/experiments", tags=["experiments"])
ws_router = APIRouter(tags=["stream"])

COMMAND_PERMS = {"validate": "experiment.control", "initialise": "experiment.control", "start": "experiment.control",
                 "pause": "experiment.control", "resume": "experiment.control", "step": "experiment.control",
                 "stop": "experiment.control", "reset": "experiment.control", "record": "experiment.control",
                 "archive": "experiment.archive"}


def _exp(db: Session, eid: str, p: Principal) -> Experiment:
    e = db.get(Experiment, eid)
    if e is None:
        raise ApiError(404, "EXPERIMENT_NOT_FOUND", f"Experiment {eid} not found.")
    if p.role not in ("admin", "reviewer") and db.get(WorkspaceMember, (e.workspace_id, p.id)) is None:
        raise ApiError(403, "NOT_A_MEMBER", "You are not a member of this experiment's workspace.")
    return e


def _rt(eid: str):
    rt = svc.runtime(eid)
    if rt is None:
        raise ApiError(409, "RUNTIME_NOT_ATTACHED", "No live runtime is attached to this experiment.")
    return rt


def _exp_out(e: Experiment, p: Principal) -> dict[str, Any]:
    d = svc.experiment_dict(e)
    if not p.can("truth.view"):
        cfg = dict(d.get("config") or {})
        cfg["subsystem_conditions"] = "RESTRICTED"
        cfg["planned_faults"] = "RESTRICTED"
        d["config"] = cfg
        res = dict(d.get("results") or {})
        res.pop("final_truth", None)
        if "fault_tests" in res:
            res["fault_tests"] = "RESTRICTED"
        d["results"] = res
    return d


@router.get("")
def list_experiments(status: str | None = None, workspace_id: str | None = None, limit: int = 100,
                     p: Principal = Depends(require("experiment.view")), db: Session = Depends(get_db)):
    q = select(Experiment).order_by(Experiment.created_at.desc()).limit(min(limit, 500))
    if status:
        q = q.where(Experiment.status == status)
    if workspace_id:
        q = q.where(Experiment.workspace_id == workspace_id)
    if p.role not in ("admin", "reviewer"):
        wss = [m.workspace_id for m in db.query(WorkspaceMember).filter_by(user_id=p.id).all()]
        q = q.where(Experiment.workspace_id.in_(wss))
    return [svc.experiment_dict(e, include_config=False) for e in db.execute(q).scalars()]


class CreateIn(BaseModel):
    scenario_version_id: str
    title: str | None = Field(default=None, max_length=160)


@router.post("")
def create(body: CreateIn, request: Request, p: Principal = Depends(require("experiment.create")), db: Session = Depends(get_db)):
    prev = idempotent_get(db, request, p)
    if prev is not None:
        return prev.response
    sv = db.get(ScenarioVersion, body.scenario_version_id)
    if sv is None:
        raise ApiError(404, "SCENARIO_VERSION_NOT_FOUND", "Scenario version not found.")
    ws = db.get(Workspace, sv.scenario.workspace_id)
    if p.role != "admin" and db.get(WorkspaceMember, (ws.id, p.id)) is None:
        raise ApiError(403, "NOT_A_MEMBER", "You are not a member of the scenario's workspace.")
    if ws.kind == "demonstration" and sv.status != "approved":
        raise ApiError(409, "SCENARIO_NOT_APPROVED", "Demonstration workspace runs require an approved scenario revision.")
    if sv.status == "draft" and ws.kind != "test":
        raise ApiError(409, "SCENARIO_NOT_VALIDATED", "Draft scenario revisions can only be run in a test workspace.")
    e = svc.create_experiment(db, p, sv.id, body.title)
    out = svc.experiment_dict(e)
    idempotent_put(db, request, p, out)
    return out


@router.get("/{eid}")
def get_experiment(eid: str, p: Principal = Depends(require("experiment.view")), db: Session = Depends(get_db)):
    return _exp_out(_exp(db, eid, p), p)


class CommandIn(BaseModel):
    ticks: int | None = Field(default=None, ge=1, le=600)
    reason: str | None = Field(default=None, max_length=500)
    enabled: bool | None = None


@router.post("/{eid}/commands/{cmd}")
def command(eid: str, cmd: str, request: Request, body: CommandIn | None = None, p: Principal = Depends(require("experiment.view")),
            db: Session = Depends(get_db)):
    perm = COMMAND_PERMS.get(cmd)
    if perm is None:
        raise ApiError(404, "UNKNOWN_COMMAND", f"Unknown command {cmd}", {"allowed": sorted(COMMAND_PERMS)})
    if not p.can(perm):
        audit.record(db, actor_id=p.id, actor_role=p.role, action="authorization.denied", resource_type="experiment", resource_id=eid,
                     outcome="denied", reason_code="MISSING_PERMISSION", correlation_id=p.correlation_id, detail={"command": cmd})
        raise ApiError(403, "FORBIDDEN", "Your role does not permit this action.", {"required": [perm]})
    prev = idempotent_get(db, request, p)
    if prev is not None:
        return prev.response
    _exp(db, eid, p)
    out = svc.command(db, p, eid, cmd, (body.model_dump(exclude_none=True) if body else {}))
    idempotent_put(db, request, p, out)
    return out


@router.get("/{eid}/snapshot")
def snapshot(eid: str, p: Principal = Depends(require("cockpit.view", "experiment.view", any_of=True)), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    rt = svc.runtime(eid)
    if rt is None:
        return {"type": "no_runtime", "experiment_id": eid, "message": "No live runtime attached. Use Recording & Replay for finished runs."}
    return filter_frame(rt.snapshot(), p.permissions)


# ------------------------------------------------------------------ fault tests and controller actions
def _can_inject(db: Session, p: Principal, e: Experiment) -> None:
    ws = db.get(Workspace, e.workspace_id)
    if p.can("fault.inject"):
        return
    if p.can("fault.inject.test") and ws.kind == "test":
        return
    audit.record(db, actor_id=p.id, actor_role=p.role, action="authorization.denied", resource_type="experiment", resource_id=e.id,
                 outcome="denied", reason_code="FAULT_INJECTION_NOT_PERMITTED", correlation_id=p.correlation_id,
                 detail={"workspace_kind": ws.kind})
    raise ApiError(403, "FAULT_INJECTION_NOT_PERMITTED",
                   "Fault tests require fault.inject, or fault.inject.test in a test workspace." +
                   (" This is a demonstration workspace." if ws.kind == "demonstration" else ""))


class FaultIn(BaseModel):
    case_id: str
    target: str = Field(max_length=64)
    intensity_pct: int = Field(ge=0, le=100)
    duration_s: int = Field(ge=1, le=60)


@router.post("/{eid}/faults")
def inject(eid: str, body: FaultIn, p: Principal = Depends(require("experiment.view")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    _can_inject(db, p, e)
    if e.status not in ("RUNNING", "PAUSED"):
        raise ApiError(409, "ILLEGAL_STATE", f"Fault tests can be injected only while RUNNING or PAUSED (state {e.status}).")
    rt = _rt(eid)
    try:
        f = rt.inject_fault(body.case_id, body.target, body.intensity_pct, body.duration_s, p.id)
    except ValueError as exc:
        raise ApiError(422, "INVALID_FAULT_TEST", str(exc))
    audit.record(db, actor_id=p.id, actor_role=p.role, action="fault.injected", resource_type="fault_test", resource_id=f.result_id,
                 experiment_id=eid, correlation_id=p.correlation_id, detail=body.model_dump())
    return {"result_id": f.result_id, "case_id": f.case_id, "target": f.target, "sim_start_s": f.start_s}


@router.post("/{eid}/faults/clear")
def clear_faults(eid: str, p: Principal = Depends(require("experiment.view")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    _can_inject(db, p, e)
    n = _rt(eid).clear_faults(p.id)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="fault.cleared", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail={"cleared": n})
    return {"cleared": n}


class ConditionIn(BaseModel):
    kind: str
    intensity: float = Field(gt=0, le=1)
    duration_s: float | None = Field(default=None, gt=0, le=3600)


@router.post("/{eid}/conditions")
def apply_condition(eid: str, body: ConditionIn, p: Principal = Depends(require("truth.view")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    _can_inject(db, p, e)
    if e.status not in ("RUNNING", "PAUSED"):
        raise ApiError(409, "ILLEGAL_STATE", "Subsystem conditions can be applied only while RUNNING or PAUSED.")
    try:
        c = _rt(eid).apply_condition(body.kind, body.intensity, body.duration_s, p.id)
    except ValueError as exc:
        raise ApiError(422, "INVALID_CONDITION", str(exc))
    audit.record(db, actor_id=p.id, actor_role=p.role, action="condition.applied", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail=body.model_dump() | {"condition_id": c.id})
    return {"condition_id": c.id, "kind": c.kind, "start_s": c.start_s}


# ------------------------------------------------------------------ Scenario Safety Controller (TR-17)
class SafetyIn(BaseModel):
    kind: str = Field(min_length=3, max_length=48)
    params: dict[str, Any] = Field(default_factory=dict)


class SafetyClearIn(BaseModel):
    condition_id: str | None = Field(default=None, max_length=16)


@router.get("/safety-controller/catalogue")
def safety_catalogue(p: Principal = Depends(require("truth.view"))):
    from ..simulation.safety_controller import CATALOGUE, MAX_ACTIVE, POST_CHECK_TIMEOUT_S
    return {"conditions": [{"kind": k, **v} for k, v in CATALOGUE.items()], "max_active": MAX_ACTIVE,
            "post_check_timeout_s": POST_CHECK_TIMEOUT_S,
            "scope": "Bounded laboratory research stimuli over fictional terrain: sensor degradation, data-feed outages, weather, "
                     "neutral civil traffic density and synthetic subsystem conditions. No combat, threat or targeting content."}


@router.get("/{eid}/safety-controller")
def safety_state(eid: str, p: Principal = Depends(require("truth.view")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    rt = _rt(eid)
    with rt.lock:
        return rt.safety.state()


@router.post("/{eid}/safety-controller/preview")
def safety_preview(eid: str, body: SafetyIn, p: Principal = Depends(require("truth.view")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    rt = _rt(eid)
    with rt.lock:
        return rt.safety.preview(body.kind, body.params)


@router.post("/{eid}/safety-controller/apply")
def safety_apply(eid: str, body: SafetyIn, request: Request, p: Principal = Depends(require("truth.view")), db: Session = Depends(get_db)):
    prev = idempotent_get(db, request, p)
    if prev is not None:
        return prev.response
    e = _exp(db, eid, p)
    _can_inject(db, p, e)
    if e.status not in ("RUNNING", "PAUSED"):
        raise ApiError(409, "ILLEGAL_STATE", "Safety-controller conditions can be applied only while RUNNING or PAUSED.")
    rt = _rt(eid)
    with rt.lock:
        pv = rt.safety.preview(body.kind, body.params)
        if not pv["valid"]:
            audit.record(db, actor_id=p.id, actor_role=p.role, action="safety_condition.rejected", resource_type="experiment",
                         resource_id=eid, outcome="failure", reason_code="INVALID_CONDITION", experiment_id=eid,
                         correlation_id=p.correlation_id, detail={"kind": body.kind, "errors": pv["errors"][:10]})
            raise ApiError(422, "INVALID_CONDITION", "Condition rejected (outside the bounded catalogue).", pv["errors"])
        try:
            a = rt.safety.apply(body.kind, body.params, p.user.username)
        except ValueError as exc:
            raise ApiError(422, "INVALID_CONDITION", str(exc))
        out = a.as_dict()
    audit.record(db, actor_id=p.id, actor_role=p.role, action="safety_condition.applied", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail={"id": out["id"], "kind": body.kind, "params": out["params"]},
                 commit=False)
    idempotent_put(db, request, p, out)
    db.commit()
    return out


@router.post("/{eid}/safety-controller/clear")
def safety_clear(eid: str, body: SafetyClearIn, p: Principal = Depends(require("truth.view")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    _can_inject(db, p, e)
    rt = _rt(eid)
    with rt.lock:
        n = rt.safety.clear(body.condition_id, p.user.username)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="safety_condition.cleared", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail={"condition_id": body.condition_id, "cleared": n})
    return {"cleared": n}


class ClearCondIn(BaseModel):
    condition_id: str | None = None


@router.post("/{eid}/conditions/clear")
def clear_condition(eid: str, body: ClearCondIn, p: Principal = Depends(require("truth.view")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    _can_inject(db, p, e)
    n = _rt(eid).clear_condition(body.condition_id, p.id)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="condition.cleared", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail={"cleared": n})
    return {"cleared": n}


class EnvIn(BaseModel):
    changes: dict[str, Any]


@router.post("/{eid}/environment")
def environment(eid: str, body: EnvIn, p: Principal = Depends(require("environment.control")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    if e.status not in ("INITIALISED", "RUNNING", "PAUSED"):
        raise ApiError(409, "ILLEGAL_STATE", "Environment can be changed only for a live experiment.")
    if "terrain" in body.changes:
        raise ApiError(422, "TERRAIN_FIXED", "Terrain is fixed for the duration of an experiment; create a new scenario revision.")
    errs = validate_environment(body.changes, partial=True)
    if errs or not body.changes:
        raise ApiError(422, "INVALID_ENVIRONMENT", "Environment change rejected (outside approved limits).", errs or ["no changes"])
    r = _rt(eid).set_environment(body.changes, p.id)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="environment.changed", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail={"changes": body.changes, "revision": r["revision"]})
    return r


class FlightCommandIn(BaseModel):
    altitude_ft: float | None = Field(default=None, ge=1000, le=39000)
    ias_kt: float | None = Field(default=None, ge=150, le=420)
    heading_deg: float | None = Field(default=None, ge=0, lt=360)


@router.post("/{eid}/flight-command")
def flight_command(eid: str, body: FlightCommandIn, p: Principal = Depends(require("flight.command")), db: Session = Depends(get_db)):
    """Select autopilot targets for the simulated aircraft (within the GRAM-1 envelope); audited."""
    e = _exp(db, eid, p)
    if e.status not in ("INITIALISED", "RUNNING", "PAUSED"):
        raise ApiError(409, "ILLEGAL_STATE", "Flight commands can be given only to a live experiment.")
    if body.altitude_ft is None and body.ias_kt is None and body.heading_deg is None:
        raise ApiError(422, "EMPTY_COMMAND", "Give at least one of altitude_ft, ias_kt, heading_deg.")
    ap = _rt(eid).set_flight_command(None if body.altitude_ft is None else body.altitude_ft * 0.3048, body.ias_kt, body.heading_deg, p.id)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="flight.command", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail=body.model_dump(exclude_none=True))
    return ap


@router.post("/{eid}/flight-command/clear")
def flight_command_clear(eid: str, p: Principal = Depends(require("flight.command")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    if e.status not in ("INITIALISED", "RUNNING", "PAUSED"):
        raise ApiError(409, "ILLEGAL_STATE", "Flight commands can be given only to a live experiment.")
    ap = _rt(eid).clear_flight_command(p.id)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="flight.plan_resumed", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail={})
    return ap


class TrafficIn(BaseModel):
    count: int = Field(ge=0, le=12)


@router.post("/{eid}/traffic")
def traffic(eid: str, body: TrafficIn, p: Principal = Depends(require("environment.control")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    _rt(eid).set_traffic(body.count, p.id)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="traffic.changed", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail={"count": body.count})
    return {"count": body.count}


class BookmarkIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    sim_time_s: float | None = Field(default=None, ge=0)


class TimingIn(BaseModel):
    client_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    frame_seq: int | None = Field(default=None, ge=0)
    transport_ms: float | None = Field(default=None, ge=-60000, le=60000)
    render_ms: float | None = Field(default=None, ge=-60000, le=60000)
    end_to_end_ms: float | None = Field(default=None, ge=-60000, le=60000)
    clock_offset_ms: float | None = Field(default=None, ge=-3.6e6, le=3.6e6)
    rtt_ms: float | None = Field(default=None, ge=0, le=60000)
    fps: float | None = Field(default=None, ge=0, le=1000)


@router.post("/{eid}/timing")
def client_timing(eid: str, body: TimingIn, p: Principal = Depends(require("cockpit.view", "experiment.view", any_of=True)),
                  db: Session = Depends(get_db)):
    """Client-side timing report (TR-10). Recorded to the experiment timing stream; values are client measurements."""
    _exp(db, eid, p)
    rt = svc.runtime(eid)
    if rt is None:
        raise ApiError(409, "RUNTIME_NOT_ATTACHED", "No live runtime is attached to this experiment.")
    with rt.lock:
        return rt.client_timing(f"{p.id}:{body.client_id}", body.model_dump())


@router.get("/{eid}/latency")
def latency(eid: str, p: Principal = Depends(require("cockpit.view", "experiment.view", any_of=True)), db: Session = Depends(get_db)):
    """Measured stage latency (p50/p95/p99, ms) against the 40 ms laboratory budget (TR-11). Not a performance claim."""
    _exp(db, eid, p)
    rt = svc.runtime(eid)
    if rt is None:
        raise ApiError(409, "RUNTIME_NOT_ATTACHED", "No live runtime is attached to this experiment.")
    with rt.lock:
        out = rt.latency_summary()
    out["experiment_id"] = eid
    return out


@router.post("/{eid}/bookmarks")
def bookmark(eid: str, body: BookmarkIn, p: Principal = Depends(require("experiment.bookmark")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    rt = svc.runtime(eid)
    if rt is not None:
        b = rt.bookmark(body.label, p.user.username)
        t = b["sim_time_s"]
    elif body.sim_time_s is not None:  # replay bookmark on a finished experiment
        t = body.sim_time_s
    else:
        raise ApiError(422, "SIM_TIME_REQUIRED", "sim_time_s is required for experiments without a live runtime.")
    bm = Bookmark(experiment_id=e.id, sim_time_s=t, label=body.label, created_by=p.id)
    db.add(bm)
    db.commit()
    return row(bm)


@router.get("/{eid}/bookmarks")
def bookmarks(eid: str, p: Principal = Depends(require("experiment.view")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    return [row(b) for b in db.execute(select(Bookmark).where(Bookmark.experiment_id == eid).order_by(Bookmark.sim_time_s)).scalars()]


@router.get("/{eid}/events")
def events(eid: str, layer: str | None = None, limit: int = 500, after_id: int | None = None,
           p: Principal = Depends(require("experiment.view", "cockpit.view", any_of=True)), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    svc.sink().flush(3)
    q = select(ExperimentEvent).where(ExperimentEvent.experiment_id == eid).order_by(ExperimentEvent.id.desc()).limit(min(limit, 5000))
    if layer:
        q = q.where(ExperimentEvent.layer == layer)
    if after_id:
        q = q.where(ExperimentEvent.id > after_id)
    if not p.can("truth.view"):
        q = q.where(ExperimentEvent.pilot_visible.is_(True))
    return [row(x) for x in reversed(db.execute(q).scalars().all())]


@router.get("/{eid}/fault-results")
def fault_results(eid: str, p: Principal = Depends(require("truth.view")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    svc.sink().flush(3)
    rows = [row(f) for f in db.execute(select(FaultTestResult).where(FaultTestResult.experiment_id == eid)
                                       .order_by(FaultTestResult.started_at)).scalars()]
    rt = svc.runtime(eid)
    if rt is not None:  # overlay live counters for tests still active (DB row is updated at start/end)
        live = {f["id"]: f for f in ((rt.snapshot() or {}).get("controller", {}).get("faults", []))}
        for r in rows:
            if r["id"] in live:
                r.update({k: live[r["id"]][k] for k in ("status", "affected_records", "detected_records", "detection", "containment",
                                                        "notification", "recovery", "observations") if k in live[r["id"]]})
                r["live"] = True
    return rows


@router.get("/{eid}/receipts")
def receipts(eid: str, p: Principal = Depends(require("experiment.view", "cockpit.view", any_of=True)), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    svc.sink().flush(3)
    return [row(r) for r in db.execute(select(DecisionReceipt).where(DecisionReceipt.experiment_id == eid)
                                       .order_by(DecisionReceipt.seq)).scalars()]


class OptionReviewIn(BaseModel):
    decision: str = Field(pattern="^(CONSIDERED|NOT_APPLICABLE|DEFERRED)$")
    note: str = Field(default="", max_length=500)


@router.post("/{eid}/advisories/{rid}/options/{oid}/review")
def review_option(eid: str, rid: str, oid: str, body: OptionReviewIn, p: Principal = Depends(require("advisory.acknowledge")),
                  db: Session = Depends(get_db)):
    """Record the pilot's review of a listed safety option (TR-18). Recording only: the system executes nothing."""
    _exp(db, eid, p)
    rt = svc.runtime(eid)
    if rt is None:
        raise ApiError(409, "RUNTIME_NOT_ATTACHED", "Safety options can be reviewed only during a live run.")
    try:
        out = rt.review_option(rid, oid, body.decision, body.note, p.user.username)
    except KeyError as exc:
        raise ApiError(404, "NOT_FOUND", f"{exc.args[0]} not found")
    svc.sink().flush(3)
    r = db.query(DecisionReceipt).filter_by(receipt_id=rid, experiment_id=eid).one_or_none()
    if r is not None:
        r.option_reviews = list(r.option_reviews or []) + [{"option_id": oid, **out["option"]["review"]}]
    audit.record(db, actor_id=p.id, actor_role=p.role, action="advisory.option_reviewed", resource_type="decision_receipt", resource_id=rid,
                 experiment_id=eid, correlation_id=p.correlation_id, detail={"option_id": oid, "decision": body.decision}, commit=False)
    db.commit()
    return out


@router.post("/{eid}/advisories/{rid}/acknowledge")
def acknowledge(eid: str, rid: str, p: Principal = Depends(require("advisory.acknowledge")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    svc.sink().flush(3)
    r = db.query(DecisionReceipt).filter_by(receipt_id=rid, experiment_id=eid).one_or_none()
    if r is None:
        raise ApiError(404, "NOT_FOUND", "Decision receipt not found")
    if r.acknowledged_by:
        return row(r)
    r.acknowledged_by, r.acknowledged_at = p.id, utcnow()
    rt = svc.runtime(eid)
    if rt is not None:
        rt.acknowledge(rid, p.user.username)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="advisory.acknowledged", resource_type="decision_receipt", resource_id=rid,
                 experiment_id=eid, correlation_id=p.correlation_id, commit=False)
    db.commit()
    return row(r)


@router.get("/{eid}/sources/{sid}/history")
def source_history(eid: str, sid: str, p: Principal = Depends(require("data.view")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    rt = _rt(eid)
    if sid not in rt.sources:
        raise ApiError(404, "NOT_FOUND", "Source not enabled in this experiment")
    h = rt.source_history(sid)
    return {"source_id": sid, "points": [list(x) for x in h], "fields": ["sim_time_s", "value", "validity"], "data_type": "SIMULATED_OBSERVATION"}


@router.get("/{eid}/observations/{oid}")
def observation(eid: str, oid: str, p: Principal = Depends(require("data.view")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    rt = svc.runtime(eid)
    o = rt.observation(oid) if rt else None
    if o is None:
        m = db.get(ObservationMetadata, oid)
        if m is None or m.experiment_id != eid:
            raise ApiError(404, "NOT_FOUND", "Observation not retained (valid records are kept in the recording only).")
        o = row(m)
    if o.get("validity") not in ("VALID", "DEGRADED") and not p.can("data.view.invalid"):
        raise ApiError(403, "FORBIDDEN", "Inspecting non-valid records requires data.view.invalid.")
    return o


@router.get("/{eid}/observations")
def retained(eid: str, validity: str | None = None, source_id: str | None = None, limit: int = 200,
             p: Principal = Depends(require("data.view")), db: Session = Depends(get_db)):
    _exp(db, eid, p)
    svc.sink().flush(3)
    q = select(ObservationMetadata).where(ObservationMetadata.experiment_id == eid).order_by(ObservationMetadata.measurement_time.desc()) \
        .limit(min(limit, 2000))
    if validity:
        q = q.where(ObservationMetadata.validity == validity)
    if source_id:
        q = q.where(ObservationMetadata.source_id == source_id)
    if not p.can("data.view.invalid"):
        q = q.where(ObservationMetadata.validity.in_(("VALID", "DEGRADED")))
    return [row(o) for o in db.execute(q).scalars()]


# ------------------------------------------------------------------ replay
_index_cache: OrderedDict[str, tuple[float, list[tuple[float, int]]]] = OrderedDict()
_index_lock = threading.Lock()


def _frame_index(eid: str) -> list[tuple[float, int]]:
    path = settings.recordings_dir / eid / "frames.jsonl"
    if not path.exists():
        raise ApiError(404, "NO_RECORDING", "No recording exists for this experiment.")
    mtime = path.stat().st_mtime
    with _index_lock:
        c = _index_cache.get(eid)
        if c and c[0] == mtime:
            return c[1]
    idx = []
    with open(path, "rb") as fh:
        off = 0
        for line in fh:
            try:
                k = line.find(b'"sim_time_s":')
                t = float(line[k + 13: line.find(b",", k)])
                idx.append((t, off))
            except ValueError:
                pass
            off += len(line)
    with _index_lock:
        _index_cache[eid] = (mtime, idx)
        while len(_index_cache) > 8:
            _index_cache.popitem(last=False)
    return idx


@router.get("/{eid}/replay/index")
def replay_index(eid: str, p: Principal = Depends(require("experiment.view")), db: Session = Depends(get_db)):
    e = _exp(db, eid, p)
    idx = _frame_index(eid)
    marks = [row(b) for b in db.execute(select(Bookmark).where(Bookmark.experiment_id == eid)).scalars()]
    svc.sink().flush(3)
    evq = select(ExperimentEvent).where(ExperimentEvent.experiment_id == eid, ExperimentEvent.severity.in_(("caution", "warning")))
    if not p.can("truth.view"):
        evq = evq.where(ExperimentEvent.pilot_visible.is_(True))
    evs = [{"sim_time_s": x.sim_time_s, "kind": x.kind, "message": x.message, "severity": x.severity}
           for x in db.execute(evq.order_by(ExperimentEvent.id).limit(500)).scalars()]
    return {"experiment_id": eid, "status": e.status, "frames": len(idx), "t_start": idx[0][0] if idx else None,
            "t_end": idx[-1][0] if idx else None, "bookmarks": marks, "markers": evs,
            "recording_ref": e.recording_ref, "data_label": "RECORDED SYNTHETIC SIMULATION"}


@router.get("/{eid}/replay/frames")
def replay_frames(eid: str, t: float = 0.0, count: int = 1, stride: int = 1, p: Principal = Depends(require("experiment.view")),
                  db: Session = Depends(get_db)):
    _exp(db, eid, p)
    idx = _frame_index(eid)
    if not idx:
        return {"frames": []}
    import bisect
    i = min(bisect.bisect_left([x[0] for x in idx], t), len(idx) - 1)
    count, stride = max(1, min(count, 200)), max(1, min(stride, 100))
    out = []
    with open(settings.recordings_dir / eid / "frames.jsonl", "rb") as fh:
        for j in range(i, min(len(idx), i + count * stride), stride):
            fh.seek(idx[j][1])
            fr = json.loads(fh.readline())
            fr["replay"] = True
            out.append(filter_frame(fr, p.permissions))
    return {"frames": out, "position": i, "total": len(idx)}


# ------------------------------------------------------------------ WebSocket
@ws_router.websocket("/ws/experiments/{eid}")
async def stream(ws: WebSocket, eid: str):
    """First message must be {"type":"auth","token":...}. Frames are filtered per role before sending."""
    await ws.accept()
    try:
        msg = await asyncio.wait_for(ws.receive_json(), timeout=5)
    except Exception:
        await ws.close(code=4401)
        return
    token = msg.get("token") if isinstance(msg, dict) and msg.get("type") == "auth" else None
    if not token:
        await ws.close(code=4401)
        return

    def check() -> set[str] | None:
        db = SessionLocal()
        try:
            user, _s = resolve_token(db, token)
            perms = rbac.permissions_for(user.role_name)
            if not ({"cockpit.view", "experiment.view"} & perms):
                return None
            e = db.get(Experiment, eid)
            if e is None:
                return None
            if user.role_name not in ("admin", "reviewer") and db.get(WorkspaceMember, (e.workspace_id, user.id)) is None:
                return None
            return perms
        except ApiError:
            return None
        finally:
            db.close()

    perms = await asyncio.to_thread(check)
    if perms is None:
        await ws.send_json({"type": "error", "code": "UNAUTHORISED"})
        await ws.close(code=4403)
        return
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue(maxsize=4)
    hub.subscribe(eid, loop, q)
    await ws.send_json({"type": "hello", "experiment_id": eid, "role_filtered": "truth.view" not in perms})
    rt = svc.runtime(eid)
    if rt is not None and rt.last_frame:
        await ws.send_text(json.dumps(filter_frame(rt.last_frame, perms), default=str))
    last_check = time.monotonic()

    async def reader():
        while True:
            m = await ws.receive_text()
            if m == "ping":
                await ws.send_text('{"type":"pong"}')

    rtask = asyncio.create_task(reader())
    try:
        while True:
            try:
                frame = await asyncio.wait_for(q.get(), timeout=2.0)
            except asyncio.TimeoutError:
                frame = None
            if rtask.done():
                break
            if time.monotonic() - last_check > 30:
                perms = await asyncio.to_thread(check)
                last_check = time.monotonic()
                if perms is None:
                    await ws.send_json({"type": "error", "code": "SESSION_ENDED"})
                    break
            if frame is None:
                if svc.runtime(eid) is None:
                    await ws.send_json({"type": "ended", "experiment_id": eid})
                    await asyncio.sleep(3)
                continue
            out = dict(filter_frame(frame, perms))
            out["ws_send_wall"] = time.time()          # server wall clock at send (client estimates offset via /api/system/time)
            rtn = svc.runtime(eid)
            if rtn is not None:
                rtn.record_send((frame.get("timing") or {}).get("frame_built_mono_ms"))
            await ws.send_text(json.dumps(out, default=str))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.unsubscribe(eid, loop, q)
        rtask.cancel()
        try:
            await ws.close()
        except Exception:
            pass


# ------------------------------------------------------------------ recorded sensor data: export + validation
def _flush_recording(eid: str) -> None:
    rt = svc.runtime(eid)
    if rt is not None and getattr(rt, "recorder", None):
        with rt.lock:
            rt.recorder.flush()


@router.get("/{eid}/sensor-data/export")
def sensor_data_export(eid: str, format: str = "csv", include_truth: bool = False, sources: str | None = None,
                       t_from: float | None = None, t_to: float | None = None,
                       p: Principal = Depends(require("sensor.export")), db: Session = Depends(get_db)):
    """Recorded observations of a run (every ingested record with its validation outcome). Truth columns
    (reference value, error, declared sigma, fault labels) require truth.view."""
    _exp(db, eid, p)
    if format not in ("csv", "parquet"):
        raise ApiError(422, "UNSUPPORTED_FORMAT", "format must be csv or parquet.")
    if include_truth and not p.can("truth.view"):
        raise ApiError(403, "FORBIDDEN", "Exporting reference truth and fault labels requires truth.view.")
    _flush_recording(eid)
    srcs = {s.strip() for s in sources.split(",") if s.strip()} if sources else None
    try:
        rows = sdata.load_rows(eid, include_truth, srcs, t_from, t_to)
    except sdata.NoRecording:
        raise ApiError(404, "NO_RECORDING", "This experiment has no recording (recording was disabled or the run was never started).")
    cols = sdata.BASE_COLUMNS + (sdata.TRUTH_COLUMNS if include_truth else [])
    e = db.get(Experiment, eid)
    meta = {"prism.notice": sdata.NOTICE, "prism.experiment_id": eid, "prism.scenario_version_id": e.scenario_version_id or "",
            "prism.config_hash": e.config_hash or "", "prism.seed": str(e.seed), "prism.includes_truth": str(include_truth).lower()}
    data = sdata.to_csv(rows, cols) if format == "csv" else sdata.to_parquet(rows, cols, meta)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="sensor_data.exported", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id,
                 detail={"format": format, "include_truth": include_truth, "rows": len(rows), "sources": sorted(srcs) if srcs else "all"})
    name = f"{eid}_sensor_data{'_with_truth' if include_truth else ''}.{format}"
    return Response(content=data, media_type="text/csv" if format == "csv" else "application/vnd.apache.parquet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "X-PRISM-Data-Notice": sdata.NOTICE,
                             "X-PRISM-Rows": str(len(rows))})


@router.post("/{eid}/sensor-data/validate")
def sensor_data_validate(eid: str, p: Principal = Depends(require("truth.view")), db: Session = Depends(get_db)):
    """Statistical (noise model) and physical-consistency validation of the run's recorded synthetic sensor data."""
    _exp(db, eid, p)
    _flush_recording(eid)
    conds = []
    for ev in sdata._iter_jsonl(sdata.recording_dir(eid) / "events.jsonl"):
        if ev.get("kind") == "SUBSYSTEM_CONDITION_APPLIED":
            conds.append(ev.get("data") or {})
    try:
        rep = sdata.validate(eid, conds)
    except sdata.NoRecording:
        raise ApiError(404, "NO_RECORDING", "This experiment has no recording (recording was disabled or the run was never started).")
    audit.record(db, actor_id=p.id, actor_role=p.role, action="sensor_data.validated", resource_type="experiment", resource_id=eid,
                 experiment_id=eid, correlation_id=p.correlation_id,
                 detail={k: rep[k] for k in ("overall", "sources_tested", "sources_passed", "physical_checks_run", "physical_checks_passed")}
                 | {"failed": rep["failed"][:20]})
    return rep
