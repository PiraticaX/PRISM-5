"""Shared router helpers: serialisation, role-based frame filtering, idempotency."""
from __future__ import annotations

import copy
import datetime as dt
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from ..deps import Principal
from ..models import IdempotencyRecord

RESTRICTED_FRAME_KEYS = ("controller",)


def row(o: Any, skip: tuple[str, ...] = ()) -> dict[str, Any]:
    out = {}
    for c in o.__table__.columns:
        if c.name in skip:
            continue
        v = getattr(o, c.name)
        out[c.name] = v.isoformat() if isinstance(v, (dt.datetime, dt.date)) else v
    return out


def filter_event(ev: dict[str, Any], perms: set[str]) -> bool:
    return "truth.view" in perms or bool(ev.get("pilot_visible", True))


def filter_frame(frame: dict[str, Any] | None, perms: set[str]) -> dict[str, Any] | None:
    """Remove hidden reference truth, fault labels and non-pilot-visible events for roles without truth.view."""
    if frame is None:
        return None
    if "truth.view" in perms:
        return frame
    f = {k: v for k, v in frame.items() if k not in RESTRICTED_FRAME_KEYS}
    f["events"] = [e for e in frame.get("events", []) if e.get("pilot_visible", True)]
    env = frame.get("environment") or {}
    # configured environment is a controller input (reference); pilots see observed values + public context only
    cfgd = env.get("configured") or {}
    f["environment"] = {"observed": env.get("observed"), "revision": env.get("revision"),
                        "context": {k: cfgd.get(k) for k in ("time_of_day_h", "terrain", "cloud_cover_okta", "cloud_base_m",
                                                            "precipitation")},
                        "note": "Configured reference environment is restricted; observed values come from ENV sources."}
    f["restricted"] = ["controller.truth", "controller.faults", "environment.configured", "non-pilot-visible events"]
    return f


def idempotent_get(db: Session, request: Request, p: Principal) -> IdempotencyRecord | None:
    key = request.headers.get("idempotency-key")
    if not key:
        return None
    rec = db.get(IdempotencyRecord, f"{p.id}:{key}"[:96])
    if rec is not None and rec.endpoint != request.url.path:
        return None
    return rec


def idempotent_put(db: Session, request: Request, p: Principal, response: dict[str, Any], status: int = 200) -> None:
    key = request.headers.get("idempotency-key")
    if not key:
        return
    import json
    db.merge(IdempotencyRecord(key=f"{p.id}:{key}"[:96], user_id=p.id, endpoint=request.url.path,
                               response=json.loads(json.dumps(response, default=str)), status_code=status))
    db.commit()


def deep(o: Any) -> Any:
    return copy.deepcopy(o)
