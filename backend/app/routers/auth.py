"""Authentication: login, logout, session lock/unlock, password change, one-time reset-code redemption."""
from __future__ import annotations

import datetime as dt
import secrets

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import audit, rbac
from ..config import settings
from ..db import get_db
from ..deps import Principal, current_principal, current_principal_allow_locked
from ..errors import ApiError
from ..models import AuthSession, PasswordResetRequest, SecurityEvent, User, WorkspaceMember, utcnow
from ..security import hash_password, login_ip_limiter, new_token, password_policy_errors, token_hash, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class UnlockIn(BaseModel):
    password: str = Field(max_length=256)


class RedeemIn(BaseModel):
    username: str = Field(max_length=64)
    code: str = Field(max_length=64)
    new_password: str = Field(max_length=256)


class ResetRequestIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)


class WorkspaceIn(BaseModel):
    workspace_id: str


_DUMMY_HASH = hash_password(secrets.token_hex(16))
GENERIC = "Sign-in failed. Check the username and password."


def user_payload(db: Session, u: User, s: AuthSession) -> dict:
    wss = [m.workspace_id for m in db.query(WorkspaceMember).filter_by(user_id=u.id).all()]
    return {"id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role_name,
            "role_display": rbac.ROLES[u.role_name][0], "permissions": sorted(rbac.permissions_for(u.role_name)),
            "must_change_password": u.must_change_password, "is_demo_account": u.is_demo_account,
            "account_expires_at": u.account_expires_at.isoformat() if u.account_expires_at else None,
            "workspaces": wss, "session": {"id": s.id, "expires_at": s.expires_at.isoformat(), "locked": s.locked,
                                           "workspace_id": s.workspace_id, "idle_timeout_minutes": settings.session_idle_minutes}}


def _sec(db: Session, kind: str, sev: str, detail: str, actor: str | None, ip: str | None, cid: str | None) -> None:
    db.add(SecurityEvent(kind=kind, severity=sev, detail=detail, actor_id=actor, source_ip=ip, correlation_id=cid,
                         resource_type="auth"))


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    cid = getattr(request.state, "correlation_id", None)
    if not login_ip_limiter.hit(ip):
        _sec(db, "LOGIN_RATE_LIMITED", "warning", "Too many sign-in attempts from this address.", None, ip, cid)
        db.commit()
        raise ApiError(429, "RATE_LIMITED", "Too many sign-in attempts. Wait a minute and try again.")
    u = db.query(User).filter(User.username == body.username.strip()).one_or_none()
    now = utcnow()

    def fail(reason: str, actor: str | None):
        audit.record(db, actor_id=actor or "anonymous", actor_role=u.role_name if u else "none", action="auth.login",
                     resource_type="session", outcome="failure", reason_code=reason, correlation_id=cid,
                     detail={"username": body.username[:64], "ip": ip}, actor_kind="user" if actor else "anonymous")
        raise ApiError(401, "LOGIN_FAILED", GENERIC)

    if u is None or u.id == "USR-SYSTEM":
        verify_password(_DUMMY_HASH, body.password)  # timing equalisation
        fail("UNKNOWN_USER", None)
    if u.locked_until and u.locked_until > now:
        _sec(db, "LOGIN_WHILE_LOCKED", "warning", f"Sign-in attempted on locked account {u.username}.", u.id, ip, cid)
        db.commit()
        raise ApiError(423, "ACCOUNT_LOCKED", "Account temporarily locked after repeated failures. Try again later or contact an administrator.",
                       {"retry_after_s": int((u.locked_until - now).total_seconds())})
    if not verify_password(u.password_hash, body.password):
        u.failed_attempts += 1
        if u.failed_attempts >= settings.login_max_failures:
            u.locked_until = now + dt.timedelta(seconds=settings.login_lockout_seconds)
            u.failed_attempts = 0
            _sec(db, "ACCOUNT_LOCKOUT", "warning", f"Account {u.username} locked for {settings.login_lockout_seconds} s.", u.id, ip, cid)
        db.commit()
        fail("BAD_PASSWORD", u.id)
    if u.status != "active":
        fail("ACCOUNT_" + u.status.upper(), u.id)
    if u.account_expires_at and u.account_expires_at <= now:
        u.status = "expired"
        db.commit()
        fail("ACCOUNT_EXPIRED", u.id)
    u.failed_attempts, u.locked_until, u.last_login_at = 0, None, now
    token = new_token()
    wss = [m.workspace_id for m in db.query(WorkspaceMember).filter_by(user_id=u.id).all()]
    s = AuthSession(user_id=u.id, token_hash=token_hash(token), expires_at=now + dt.timedelta(hours=settings.session_absolute_hours),
                    client_ip=ip, workspace_id=("WS-DEMO" if "WS-DEMO" in wss else (wss[0] if wss else None)))
    db.add(s)
    db.flush()
    audit.record(db, actor_id=u.id, actor_role=u.role_name, action="auth.login", resource_type="session", resource_id=s.id,
                 correlation_id=cid, detail={"ip": ip}, commit=False)
    db.commit()
    return {"token": token, "token_type": "bearer", "user": user_payload(db, u, s)}


@router.post("/logout")
def logout(p: Principal = Depends(current_principal_allow_locked), db: Session = Depends(get_db)):
    p.session.revoked = True
    audit.record(db, actor_id=p.id, actor_role=p.role, action="auth.logout", resource_type="session", resource_id=p.session.id,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(p: Principal = Depends(current_principal_allow_locked), db: Session = Depends(get_db)):
    return user_payload(db, p.user, p.session)


@router.post("/lock")
def lock(p: Principal = Depends(current_principal_allow_locked), db: Session = Depends(get_db)):
    p.session.locked = True
    audit.record(db, actor_id=p.id, actor_role=p.role, action="auth.session_locked", resource_type="session", resource_id=p.session.id,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return {"locked": True}


@router.post("/unlock")
def unlock(body: UnlockIn, p: Principal = Depends(current_principal_allow_locked), db: Session = Depends(get_db)):
    if not verify_password(p.user.password_hash, body.password):
        audit.record(db, actor_id=p.id, actor_role=p.role, action="auth.session_unlock", resource_type="session",
                     resource_id=p.session.id, outcome="failure", reason_code="BAD_PASSWORD", correlation_id=p.correlation_id)
        p.user.failed_attempts += 1
        if p.user.failed_attempts >= settings.login_max_failures:
            p.session.revoked = True
            p.user.failed_attempts = 0
            db.commit()
            raise ApiError(401, "SESSION_REVOKED", "Too many failed unlock attempts; session ended. Sign in again.")
        db.commit()
        raise ApiError(401, "UNLOCK_FAILED", "Password incorrect.")
    p.session.locked = False
    p.user.failed_attempts = 0
    audit.record(db, actor_id=p.id, actor_role=p.role, action="auth.session_unlocked", resource_type="session", resource_id=p.session.id,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return {"locked": False}


@router.post("/change-password")
def change_password(body: PasswordChangeIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    if not verify_password(p.user.password_hash, body.current_password):
        audit.record(db, actor_id=p.id, actor_role=p.role, action="auth.password_change", resource_type="user", resource_id=p.id,
                     outcome="failure", reason_code="BAD_PASSWORD", correlation_id=p.correlation_id)
        raise ApiError(401, "BAD_PASSWORD", "Current password is incorrect.")
    errs = password_policy_errors(body.new_password)
    if body.new_password == body.current_password:
        errs.append("New password must differ from the current password.")
    if errs:
        raise ApiError(422, "PASSWORD_POLICY", "Password does not meet policy.", errs)
    p.user.password_hash = hash_password(body.new_password)
    p.user.must_change_password = False
    # revoke all other sessions of this user
    db.query(AuthSession).filter(AuthSession.user_id == p.id, AuthSession.id != p.session.id).update({"revoked": True})
    audit.record(db, actor_id=p.id, actor_role=p.role, action="auth.password_changed", resource_type="user", resource_id=p.id,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return {"ok": True}


@router.post("/workspace")
def select_workspace(body: WorkspaceIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    if db.get(WorkspaceMember, (body.workspace_id, p.id)) is None:
        raise ApiError(403, "NOT_A_MEMBER", "You are not a member of that workspace.")
    p.session.workspace_id = body.workspace_id
    m = db.get(WorkspaceMember, (body.workspace_id, p.id))
    m.last_opened_at = utcnow()
    db.commit()
    return user_payload(db, p.user, p.session)


@router.post("/reset/request")
def reset_request(body: ResetRequestIn, request: Request, db: Session = Depends(get_db)):
    """Records a reset request for administrator action. Response is identical whether or not the user exists."""
    username = body.username
    ip = request.client.host if request.client else "unknown"
    if not login_ip_limiter.hit(ip):
        raise ApiError(429, "RATE_LIMITED", "Too many requests.")
    u = db.query(User).filter(User.username == str(username)[:64]).one_or_none()
    db.add(PasswordResetRequest(username=str(username)[:64], user_id=u.id if u else None))
    db.commit()
    return {"ok": True, "message": "If the account exists, an administrator will issue a one-time reset code through a separate channel."}


@router.post("/reset/redeem")
def reset_redeem(body: RedeemIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    if not login_ip_limiter.hit(ip):
        raise ApiError(429, "RATE_LIMITED", "Too many requests.")
    now = utcnow()
    req = (db.query(PasswordResetRequest).filter(PasswordResetRequest.username == body.username, PasswordResetRequest.status == "issued")
           .order_by(PasswordResetRequest.requested_at.desc()).first())
    if req is None or req.code_hash != token_hash(body.code.strip()) or (req.code_expires_at and req.code_expires_at < now):
        audit.record(db, actor_id="anonymous", actor_role="none", action="auth.reset_redeem", resource_type="user", outcome="failure",
                     reason_code="INVALID_CODE", detail={"username": body.username[:64]}, actor_kind="anonymous")
        raise ApiError(401, "INVALID_RESET_CODE", "Reset code invalid or expired.")
    errs = password_policy_errors(body.new_password)
    if errs:
        raise ApiError(422, "PASSWORD_POLICY", "Password does not meet policy.", errs)
    u = db.get(User, req.user_id)
    u.password_hash = hash_password(body.new_password)
    u.must_change_password, u.failed_attempts, u.locked_until = False, 0, None
    req.status = "used"
    db.query(AuthSession).filter(AuthSession.user_id == u.id).update({"revoked": True})
    audit.record(db, actor_id=u.id, actor_role=u.role_name, action="auth.password_reset", resource_type="user", resource_id=u.id, commit=False)
    db.commit()
    return {"ok": True}
