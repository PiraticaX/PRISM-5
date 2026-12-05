"""Append-only, SHA-384 hash-chained audit trail (FDD §45–47).

Never pass passwords, tokens, private keys or shared secrets in `detail`; `_scrub` removes
known secret-bearing keys defensively.
"""
from __future__ import annotations

from datetime import timezone
import hashlib
import json
import threading
import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import APP_VERSION
from .models import AuditEvent, utcnow

GENESIS = "0" * 96
_lock = threading.Lock()
_SECRET_KEYS = {"password", "new_password", "token", "secret", "private_key", "shared_secret", "code", "reset_code",
                "dk", "sk", "authorization"}


def _scrub(d: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in (d or {}).items():
        if k.lower() in _SECRET_KEYS:
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = _scrub(v)
        else:
            out[k] = v
    return out


def canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()


def compute_hash(prev_hash: str, fields: dict[str, Any]) -> str:
    return hashlib.sha384(prev_hash.encode() + canonical(fields)).hexdigest()


def _utc_iso(t) -> str:
    return (t.astimezone(timezone.utc) if t.tzinfo else t.replace(tzinfo=timezone.utc)).isoformat()


def _hash_fields(ev: AuditEvent) -> dict[str, Any]:
    return {
        # normalised to UTC: the database returns timestamptz in the session time zone, which must not change the hash
        "event_id": ev.event_id, "event_time": _utc_iso(ev.event_time), "actor_id": ev.actor_id,
        "actor_role": ev.actor_role, "actor_kind": ev.actor_kind, "workspace_id": ev.workspace_id,
        "action": ev.action, "resource_type": ev.resource_type, "resource_id": ev.resource_id,
        "outcome": ev.outcome, "reason_code": ev.reason_code, "correlation_id": ev.correlation_id,
        "application_version": ev.application_version, "evidence_reference": ev.evidence_reference,
        "experiment_id": ev.experiment_id, "detail": ev.detail,
    }


def record(db: Session, *, actor_id: str, actor_role: str, action: str, resource_type: str,
           resource_id: str | None = None, outcome: str = "success", reason_code: str | None = None,
           correlation_id: str | None = None, workspace_id: str | None = None, evidence_reference: str | None = None,
           experiment_id: str | None = None, detail: dict[str, Any] | None = None, actor_kind: str | None = None,
           commit: bool = True) -> AuditEvent:
    """Append one audit event. Serialised with a DB advisory lock so the hash chain is linear."""
    with _lock:
        db.execute(text("SELECT pg_advisory_xact_lock(424242)"))
        last = db.execute(select(AuditEvent.record_hash).order_by(AuditEvent.seq.desc()).limit(1)).scalar()
        prev = last or GENESIS
        ev = AuditEvent(
            event_id="AUD-" + uuid.uuid4().hex[:12].upper(), event_time=utcnow().replace(microsecond=(utcnow().microsecond // 1000) * 1000),
            actor_id=actor_id, actor_role=actor_role,
            actor_kind=actor_kind or ("system" if actor_id == "system" else "user"), workspace_id=workspace_id,
            action=action, resource_type=resource_type, outcome=outcome,
            resource_id=(resource_id if resource_id is None or len(resource_id) <= 64 else resource_id[:61] + "..."),
            reason_code=reason_code, correlation_id=correlation_id, application_version=APP_VERSION,
            evidence_reference=evidence_reference, experiment_id=experiment_id, detail=_scrub(detail or {}),
            prev_hash=prev, record_hash="")
        ev.record_hash = compute_hash(prev, _hash_fields(ev))
        db.add(ev)
        if commit:
            db.commit()
        else:
            db.flush()
        return ev


def verify_chain(db: Session) -> dict[str, Any]:
    prev = GENESIS
    count = 0
    for ev in db.execute(select(AuditEvent).order_by(AuditEvent.seq)).scalars():
        count += 1
        if ev.prev_hash != prev:
            return {"intact": False, "checked": count, "broken_at": ev.event_id, "reason": "prev_hash mismatch"}
        if compute_hash(prev, _hash_fields(ev)) != ev.record_hash:
            return {"intact": False, "checked": count, "broken_at": ev.event_id, "reason": "record_hash mismatch"}
        prev = ev.record_hash
    return {"intact": True, "checked": count, "head_hash": prev}


def to_dict(ev: AuditEvent) -> dict[str, Any]:
    d = _hash_fields(ev)
    d.update({"seq": ev.seq, "prev_hash": ev.prev_hash, "record_hash": ev.record_hash})
    return d


def new_correlation_id() -> str:
    return "COR-" + uuid.uuid4().hex[:16].upper()
