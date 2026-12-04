"""Audit & Evidence Vault: append-only hash-chained audit trail."""
from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..deps import Principal, require
from ..models import AuditEvent

router = APIRouter(prefix="/api/audit", tags=["audit"])


def _q(p: Principal, action: str | None, actor_id: str | None, resource_id: str | None, experiment_id: str | None, outcome: str | None,
       limit: int):
    q = select(AuditEvent).order_by(AuditEvent.seq.desc()).limit(min(limit, 5000))
    if not p.can("audit.view"):
        q = q.where(AuditEvent.actor_id == p.id)  # audit.view.own
    if action:
        q = q.where(AuditEvent.action.like(f"{action}%"))
    if actor_id:
        q = q.where(AuditEvent.actor_id == actor_id)
    if resource_id:
        q = q.where(AuditEvent.resource_id == resource_id)
    if experiment_id:
        q = q.where(AuditEvent.experiment_id == experiment_id)
    if outcome:
        q = q.where(AuditEvent.outcome == outcome)
    return q


@router.get("/events")
def events(action: str | None = None, actor_id: str | None = None, resource_id: str | None = None, experiment_id: str | None = None,
           outcome: str | None = None, limit: int = 300, p: Principal = Depends(require("audit.view", "audit.view.own", any_of=True)),
           db: Session = Depends(get_db)):
    return {"scope": "all" if p.can("audit.view") else "own",
            "events": [audit.to_dict(e) for e in db.execute(_q(p, action, actor_id, resource_id, experiment_id, outcome, limit)).scalars()]}


@router.get("/verify")
def verify(p: Principal = Depends(require("audit.view")), db: Session = Depends(get_db)):
    r = audit.verify_chain(db)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="audit.chain_verified", resource_type="audit_chain",
                 outcome="success" if r["intact"] else "failure", correlation_id=p.correlation_id, detail=r)
    return r


@router.get("/export")
def export(fmt: str = "json", action: str | None = None, experiment_id: str | None = None,
           p: Principal = Depends(require("audit.export")), db: Session = Depends(get_db)):
    rows = [audit.to_dict(e) for e in db.execute(_q(p, action, None, None, experiment_id, None, 5000)).scalars()]
    audit.record(db, actor_id=p.id, actor_role=p.role, action="audit.exported", resource_type="audit_chain", correlation_id=p.correlation_id,
                 detail={"rows": len(rows), "format": fmt})
    if fmt == "csv":
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            w.writeheader()
            for r in rows:
                w.writerow({k: json.dumps(v, default=str) if isinstance(v, (dict, list)) else v for k, v in r.items()})
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="audit.csv"'})
    return Response(json.dumps(rows, default=str, indent=1), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="audit.json"'})
