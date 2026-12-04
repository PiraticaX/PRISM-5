"""Administration: users, roles matrix, sessions, reset codes, security events."""
from __future__ import annotations

import datetime as dt
import secrets

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, rbac
from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import AuthSession, PasswordResetRequest, SecurityEvent, User, Workspace, WorkspaceMember, utcnow
from ..security import generate_password, hash_password, token_hash
from ._common import row

router = APIRouter(prefix="/api/admin", tags=["admin"])


def user_dict(db: Session, u: User) -> dict:
    d = row(u, skip=("password_hash",))
    d["workspaces"] = [m.workspace_id for m in db.query(WorkspaceMember).filter_by(user_id=u.id).all()]
    d["active_sessions"] = db.query(AuthSession).filter(AuthSession.user_id == u.id, AuthSession.revoked.is_(False),
                                                        AuthSession.expires_at > utcnow()).count()
    return d


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=128)
    role: str
    workspaces: list[str] = ["WS-DEMO"]
    expires_days: int | None = Field(default=None, ge=1, le=3650)


class UserPatch(BaseModel):
    role: str | None = None
    status: str | None = None
    display_name: str | None = Field(default=None, max_length=128)
    workspaces: list[str] | None = None


@router.get("/users")
def users(p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)):
    return [user_dict(db, u) for u in db.execute(select(User).where(User.id != "USR-SYSTEM").order_by(User.username)).scalars()]


@router.post("/users")
def create_user(body: UserIn, p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)):
    if body.role not in rbac.ROLES:
        raise ApiError(422, "UNKNOWN_ROLE", f"Role must be one of {sorted(rbac.ROLES)}")
    if db.query(User).filter(User.username == body.username).first():
        raise ApiError(409, "USERNAME_TAKEN", "Username already exists.")
    for w in body.workspaces:
        if db.get(Workspace, w) is None:
            raise ApiError(422, "UNKNOWN_WORKSPACE", f"Workspace {w} not found.")
    pw = generate_password(18)
    u = User(username=body.username, display_name=body.display_name, role_name=body.role, password_hash=hash_password(pw),
             must_change_password=True, created_by=p.id,
             account_expires_at=(utcnow() + dt.timedelta(days=body.expires_days)) if body.expires_days else None)
    db.add(u)
    db.flush()
    for w in body.workspaces:
        db.add(WorkspaceMember(workspace_id=w, user_id=u.id))
    audit.record(db, actor_id=p.id, actor_role=p.role, action="user.created", resource_type="user", resource_id=u.id,
                 correlation_id=p.correlation_id, detail={"username": u.username, "role": u.role_name}, commit=False)
    db.commit()
    return {"user": user_dict(db, u), "temporary_password": pw,
            "notice": "Shown once. Not stored or logged. The user must change it at first sign-in."}


@router.patch("/users/{uid}")
def patch_user(uid: str, body: UserPatch, p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None or u.id == "USR-SYSTEM":
        raise ApiError(404, "NOT_FOUND", "User not found")
    changes = {}
    if body.role is not None:
        if body.role not in rbac.ROLES:
            raise ApiError(422, "UNKNOWN_ROLE", "Unknown role")
        if u.id == p.id and body.role != "admin":
            raise ApiError(409, "SELF_DEMOTION", "Administrators cannot remove their own administrator role.")
        changes["role"] = [u.role_name, body.role]
        u.role_name = body.role
    if body.status is not None:
        if body.status not in ("active", "disabled"):
            raise ApiError(422, "INVALID_STATUS", "status must be active or disabled")
        if u.id == p.id and body.status != "active":
            raise ApiError(409, "SELF_DISABLE", "Administrators cannot disable their own account.")
        changes["status"] = [u.status, body.status]
        u.status = body.status
    if body.display_name:
        u.display_name = body.display_name
    if body.workspaces is not None:
        db.query(WorkspaceMember).filter_by(user_id=u.id).delete()
        for w in body.workspaces:
            db.add(WorkspaceMember(workspace_id=w, user_id=u.id))
        changes["workspaces"] = body.workspaces
    if "role" in changes or changes.get("status", [None, None])[1] == "disabled":
        db.query(AuthSession).filter(AuthSession.user_id == u.id).update({"revoked": True})
    audit.record(db, actor_id=p.id, actor_role=p.role, action="user.updated", resource_type="user", resource_id=u.id,
                 correlation_id=p.correlation_id, detail=changes, commit=False)
    db.commit()
    return user_dict(db, u)


@router.post("/users/{uid}/unlock")
def unlock_user(uid: str, p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None:
        raise ApiError(404, "NOT_FOUND", "User not found")
    u.locked_until, u.failed_attempts = None, 0
    audit.record(db, actor_id=p.id, actor_role=p.role, action="user.unlocked", resource_type="user", resource_id=u.id,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return user_dict(db, u)


@router.post("/users/{uid}/reset-code")
def issue_reset_code(uid: str, p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None or u.id == "USR-SYSTEM":
        raise ApiError(404, "NOT_FOUND", "User not found")
    code = "-".join(secrets.token_hex(3).upper() for _ in range(3))
    db.query(PasswordResetRequest).filter(PasswordResetRequest.user_id == u.id, PasswordResetRequest.status.in_(("pending", "issued"))) \
        .update({"status": "expired"})
    db.add(PasswordResetRequest(username=u.username, user_id=u.id, status="issued", code_hash=token_hash(code),
                                code_expires_at=utcnow() + dt.timedelta(minutes=30), issued_by=p.id))
    audit.record(db, actor_id=p.id, actor_role=p.role, action="user.reset_code_issued", resource_type="user", resource_id=u.id,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return {"code": code, "expires_minutes": 30, "notice": "Deliver through a separate channel. Shown once; only its hash is stored."}


@router.get("/reset-requests")
def reset_requests(p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)):
    return [row(r, skip=("code_hash",)) for r in db.execute(select(PasswordResetRequest).order_by(PasswordResetRequest.requested_at.desc())
                                                            .limit(100)).scalars()]


@router.get("/roles")
def roles(p: Principal = Depends(require("system.view"))):
    return {"roles": [{"name": k, "display_name": v[0], "description": v[1], "permissions": sorted(rbac.permissions_for(k))}
                      for k, v in rbac.ROLES.items()],
            "permissions": [{"name": k, "description": v} for k, v in rbac.PERMISSIONS.items()]}


@router.get("/sessions")
def sessions(p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)):
    q = select(AuthSession).where(AuthSession.revoked.is_(False), AuthSession.expires_at > utcnow()).order_by(AuthSession.last_seen_at.desc())
    out = []
    for s in db.execute(q).scalars():
        d = row(s, skip=("token_hash",))
        u = db.get(User, s.user_id)
        d["username"] = u.username if u else None
        out.append(d)
    return out


@router.post("/sessions/{sid}/revoke")
def revoke(sid: str, p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)):
    s = db.get(AuthSession, sid)
    if s is None:
        raise ApiError(404, "NOT_FOUND", "Session not found")
    s.revoked = True
    audit.record(db, actor_id=p.id, actor_role=p.role, action="session.revoked", resource_type="session", resource_id=sid,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return {"ok": True}


@router.get("/security-events")
def security_events(limit: int = 200, p: Principal = Depends(require("audit.view", "user.manage", any_of=True)), db: Session = Depends(get_db)):
    return [row(e) for e in db.execute(select(SecurityEvent).order_by(SecurityEvent.id.desc()).limit(min(limit, 1000))).scalars()]


@router.get("/workspaces")
def workspaces(p: Principal = Depends(require("system.view")), db: Session = Depends(get_db)):
    return [row(w) for w in db.execute(select(Workspace)).scalars()]
