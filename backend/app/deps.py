"""Request dependencies: authentication, permission enforcement, correlation IDs."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from . import audit, rbac
from .config import settings
from .db import get_db
from .errors import ApiError
from .models import AuthSession, User, utcnow
from .security import token_hash


@dataclass
class Principal:
    user: User
    session: AuthSession
    role: str
    permissions: set[str] = field(default_factory=set)
    correlation_id: str | None = None
    client_ip: str | None = None

    @property
    def id(self) -> str:
        return self.user.id

    def can(self, perm: str) -> bool:
        return perm in self.permissions


def _extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def resolve_token(db: Session, token: str, *, touch: bool = True, allow_locked: bool = False) -> tuple[User, AuthSession]:
    sess = db.query(AuthSession).filter(AuthSession.token_hash == token_hash(token)).one_or_none()
    if sess is None or sess.revoked:
        raise ApiError(401, "SESSION_INVALID", "Session is not valid. Sign in again.")
    now = utcnow()
    if sess.expires_at <= now:
        raise ApiError(401, "SESSION_EXPIRED", "Session has expired. Sign in again.")
    if now - sess.last_seen_at > dt.timedelta(minutes=settings.session_idle_minutes):
        sess.revoked = True
        db.commit()
        raise ApiError(401, "SESSION_IDLE_TIMEOUT", "Session expired after inactivity. Sign in again.")
    if sess.locked and not allow_locked:
        raise ApiError(423, "SESSION_LOCKED", "Session is locked. Re-enter your password to unlock.")
    user = db.get(User, sess.user_id)
    if user is None or user.status != "active":
        raise ApiError(401, "ACCOUNT_INACTIVE", "Account is not active.")
    if touch and (now - sess.last_seen_at).total_seconds() > 15:
        sess.last_seen_at = now
        db.commit()
    return user, sess


def current_principal_factory(allow_locked: bool = False) -> Callable:
    def _dep(request: Request, db: Session = Depends(get_db)) -> Principal:
        token = _extract_token(request)
        if not token:
            raise ApiError(401, "UNAUTHENTICATED", "Authentication required.")
        user, sess = resolve_token(db, token, allow_locked=allow_locked)
        p = Principal(user=user, session=sess, role=user.role_name, permissions=rbac.permissions_for(user.role_name),
                      correlation_id=getattr(request.state, "correlation_id", None),
                      client_ip=request.client.host if request.client else None)
        request.state.principal = p
        return p
    return _dep


current_principal = current_principal_factory()
current_principal_allow_locked = current_principal_factory(allow_locked=True)


def require(*perms: str, any_of: bool = False) -> Callable:
    """Dependency enforcing that the principal holds the permission(s). Denials are audited."""
    def _dep(request: Request, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> Principal:
        ok = any(p.can(x) for x in perms) if any_of else all(p.can(x) for x in perms)
        if not ok:
            audit.record(db, actor_id=p.id, actor_role=p.role, action="authorization.denied", resource_type="endpoint",
                         resource_id=f"{request.method} {request.url.path}", outcome="denied",
                         reason_code="MISSING_PERMISSION", correlation_id=p.correlation_id,
                         detail={"required": list(perms)})
            raise ApiError(403, "FORBIDDEN", "Your role does not permit this action.", {"required": list(perms)})
        return p
    return _dep


def audit_action(db: Session, p: Principal, action: str, resource_type: str, resource_id: str | None = None, **kw):
    return audit.record(db, actor_id=p.id, actor_role=p.role, action=action, resource_type=resource_type,
                        resource_id=resource_id, correlation_id=p.correlation_id,
                        workspace_id=kw.pop("workspace_id", p.session.workspace_id), **kw)
