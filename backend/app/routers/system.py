"""System status, startup preflight, metrics, version, storage calculator."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import APP_NAME, APP_SUBTITLE, APP_VERSION
from ..config import settings
from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import DeploymentVersion, SystemHealthRecord
from ..services import experiments, observability, startup, storage_calc
from ..simulation.runtime import hub
from ._common import row

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/health")
def health():
    """Liveness (public, no detail)."""
    return {"status": "ok"}


@router.get("/ready")
def ready():
    db_ms = observability.db_latency_ms()
    ok = db_ms is not None and startup.LAST.get("status") in ("PASS", "WARN")
    if not ok:
        raise ApiError(503, "NOT_READY", "Service not ready.", {"database": db_ms is not None, "preflight": startup.LAST.get("status")})
    return {"status": "ready"}


@router.get("/time")
def server_time():
    """Server clock for client offset estimation (NTP-style: offset = server - (t_send + t_recv) / 2)."""
    import time as _t
    return {"wall_time": _t.time(), "monotonic_s": _t.monotonic(), "clock": "server wall clock (UTC epoch seconds)"}


@router.get("/version")
def version():
    return {"name": APP_NAME, "subtitle": APP_SUBTITLE, "version": APP_VERSION, "build_id": settings.build_id,
            "environment": settings.environment, "profile": settings.deployment_profile,
            "classification": "LAB-SYNTHETIC / NON-OPERATIONAL"}


@router.get("/startup")
def startup_status():
    """Startup-screen data (public: check names, statuses and messages only; no evidence detail)."""
    L = startup.LAST
    return {"status": L["status"], "started_at": L["started_at"], "finished_at": L["finished_at"],
            "checks": [{k: c[k] for k in ("id", "name", "status", "detail", "duration_ms")} for c in L["checks"]],
            "version": APP_VERSION, "build_id": settings.build_id}


@router.post("/startup/rerun")
def startup_rerun(p: Principal = Depends(require("admin.config"))):
    return startup.run_all()


@router.get("/status")
def status(p: Principal = Depends(require("system.view")), db: Session = Depends(get_db)):
    rts = []
    for eid, rt in list(experiments.RUNTIMES.items()):
        perf = (rt.last_frame or {}).get("perf") or {}
        rts.append({"experiment_id": eid, "state": rt.state, "sim_time_s": round(rt.model.t, 2), "tick_hz": rt.tick_hz,
                    "tick_ms_p95": perf.get("tick_ms_p95"), "overruns": rt.overruns, "subscribers": hub.subscriber_count(eid),
                    "recording": bool(rt.recorder and rt.recorder.enabled)})
    lat = observability.metrics.percentiles()
    return {"host": observability.host_snapshot(), "database": {"latency_ms": observability.db_latency_ms()},
            "api": {"requests": observability.metrics.requests, "errors_5xx": observability.metrics.errors,
                    "exceptions": observability.metrics.exceptions, **lat}, "runtimes": rts,
            "hub": {"dropped_frames": hub.dropped}, "preflight": {"status": startup.LAST["status"],
                                                                 "checks": startup.LAST["checks"] if p.can("admin.config") else
                                                                 [{k: c[k] for k in ("id", "name", "status", "detail")} for c in startup.LAST["checks"]]},
            "services": {"simulation": "AVAILABLE", "advisory": "AVAILABLE", "ecop": "AVAILABLE (deterministic, local)",
                         "external_ai": "NOT USED", "kms": "NOT USED (laboratory keystore)"},
            "versions": version()}


@router.get("/health-history")
def health_history(limit: int = 240, p: Principal = Depends(require("system.view")), db: Session = Depends(get_db)):
    rows = db.execute(select(SystemHealthRecord).order_by(SystemHealthRecord.id.desc()).limit(min(limit, 2000))).scalars().all()
    return [row(r) for r in reversed(rows)]


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(p: Principal = Depends(require("system.view"))):
    h = observability.host_snapshot()
    return observability.prometheus_text({"active_runtimes": len(experiments.RUNTIMES), "host_cpu_percent": h["cpu_percent"],
                                          "host_memory_percent": h["memory_percent"], "disk_free_mb": h["disk_free_mb"]})


@router.get("/deployments")
def deployments(p: Principal = Depends(require("system.view")), db: Session = Depends(get_db)):
    return [row(d) for d in db.execute(select(DeploymentVersion).order_by(DeploymentVersion.id.desc())).scalars()]


class CalcSource(BaseModel):
    name: str = Field(max_length=64)
    rate_hz: float = Field(ge=0, le=1e7)
    payload_bytes: float = Field(ge=0, le=1e9)
    channels: float = Field(default=1, ge=1, le=10000)
    count: float = Field(default=1, ge=1, le=10000)


class CalcIn(BaseModel):
    sources: list[CalcSource] = Field(min_length=1, max_length=100)
    duration_s: float = Field(gt=0, le=1e7)
    metadata_overhead_pct: float = Field(default=10.0, ge=0, le=1000)
    compression_ratio: float = Field(default=1.0, gt=0, le=1000)
    retention_days: float = Field(default=30, ge=0, le=36500)
    experiments_per_day: float = Field(default=1, ge=0, le=10000)


@router.post("/storage-calculator")
def storage_calculator(body: CalcIn, p: Principal = Depends(require("data.view"))):
    try:
        return storage_calc.calculate([s.model_dump() for s in body.sources], body.duration_s, body.metadata_overhead_pct,
                                      body.compression_ratio, body.retention_days, body.experiments_per_day)
    except ValueError as exc:
        raise ApiError(422, "INVALID_PARAMETERS", str(exc))


@router.get("/storage-calculator/reference")
def storage_reference(p: Principal = Depends(require("data.view"))):
    return storage_calc.handbook_reference()


@router.get("/storage-usage")
def storage_usage(p: Principal = Depends(require("system.view"))):
    out = {}
    for name in ("recordings_dir", "datasets_dir", "reports_dir", "models_dir", "artifacts_dir"):
        d = getattr(settings, name)
        total = sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.exists() else 0
        out[name.replace("_dir", "")] = {"bytes": total, "data_type": "MEASURED"}
    return out
