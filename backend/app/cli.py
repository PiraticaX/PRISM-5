"""PRISM-LAB administration CLI.

    python -m app.cli migrate                    # alembic upgrade head, then seed reference data
    python -m app.cli seed                       # reference data (roles, workspaces, scenarios, catalogue, keys)
    python -m app.cli bootstrap-admin --username admin
    python -m app.cli provision-demo-users [--days 14] [--output FILE]
    python -m app.cli preflight
    python -m app.cli verify-audit

Passwords are generated randomly and printed ONCE (or written to a 0600 file). They are never logged,
never stored in plain text, and there is no default or shared password.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

from . import audit
from .config import ensure_dirs, settings
from .db import session_scope
from .models import User, WorkspaceMember, utcnow
from .security import generate_password, hash_password

DEMO_USERS = [("demo.pilot", "Demo Pilot", "pilot", ["WS-DEMO"]),
              ("demo.controller", "Demo Simulation Controller", "controller", ["WS-DEMO", "WS-TEST"]),
              ("demo.engineer", "Demo Research Engineer", "engineer", ["WS-DEMO", "WS-TEST", "WS-RESEARCH"]),
              ("demo.reviewer", "Demo Reviewer", "reviewer", ["WS-DEMO", "WS-TEST", "WS-RESEARCH"]),
              ("demo.visitor", "Demo Visitor", "visitor", ["WS-DEMO"])]


def cmd_migrate(_a) -> int:
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    command.upgrade(cfg, "head")
    print("schema at head")
    # Reference data (roles, workspaces, scenarios, catalogue) is required before any account can be
    # created; seeding is idempotent and also runs at server start-up.
    return cmd_seed(_a)


def cmd_seed(_a) -> int:
    from .seed import seed
    ensure_dirs()
    with session_scope() as db:
        seed(db)
    print("reference data seeded")
    return 0


def _emit(rows: list[dict], output: str | None) -> None:
    if output:
        p = Path(output)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(rows, fh, indent=2)
        print(f"credentials written to {p} (mode 0600). Distribute securely and delete the file.")
    else:
        print("ONE-TIME CREDENTIALS (not stored, not logged; record them now):")
        for r in rows:
            print(f"  {r['username']:<18} role={r['role']:<11} password={r['password']}")


def _members(db, uid: str, wss: list[str]) -> None:
    for w in wss:
        if db.get(WorkspaceMember, (w, uid)) is None:
            db.add(WorkspaceMember(workspace_id=w, user_id=uid))


def cmd_bootstrap_admin(a) -> int:
    with session_scope() as db:
        if db.query(User).filter(User.role_name == "admin", User.status == "active", User.id != "USR-SYSTEM").count() and not a.force:
            print("an active administrator already exists; use the Administration module to manage accounts (or --force)", file=sys.stderr)
            return 2
        if db.query(User).filter(User.username == a.username).first():
            print(f"username {a.username} already exists", file=sys.stderr)
            return 2
        pw = generate_password(20)
        u = User(username=a.username, display_name="Administrator", role_name="admin", password_hash=hash_password(pw),
                 must_change_password=True, created_by="cli")
        db.add(u)
        db.flush()
        _members(db, u.id, ["WS-DEMO", "WS-TEST", "WS-RESEARCH"])
        audit.record(db, actor_id="system", actor_role="system", action="user.bootstrap_admin", resource_type="user", resource_id=u.id,
                     detail={"username": a.username, "must_change_password": True}, commit=False)
    _emit([{"username": a.username, "role": "admin", "password": pw}], a.output)
    print("The administrator must change this password at first sign-in.")
    return 0


def cmd_provision_demo(a) -> int:
    rows = []
    exp = utcnow() + dt.timedelta(days=a.days)
    with session_scope() as db:
        for username, name, role, wss in DEMO_USERS:
            pw = generate_password(16)
            u = db.query(User).filter(User.username == username).first()
            if u is None:
                u = User(username=username, display_name=name, role_name=role, password_hash=hash_password(pw), created_by="cli",
                         must_change_password=False, is_demo_account=True, account_expires_at=exp)
                db.add(u)
                db.flush()
            else:  # re-provisioning rotates the password and extends expiry
                u.password_hash, u.account_expires_at, u.status, u.failed_attempts, u.locked_until = hash_password(pw), exp, "active", 0, None
            _members(db, u.id, wss)
            audit.record(db, actor_id="system", actor_role="system", action="user.demo_provisioned", resource_type="user", resource_id=u.id,
                         detail={"username": username, "role": role, "expires_at": exp.isoformat()}, commit=False)
            rows.append({"username": username, "role": role, "password": pw, "expires_at": exp.isoformat()})
    _emit(rows, a.output)
    print(f"Demo accounts expire {exp:%Y-%m-%d %H:%M} UTC. Re-run to rotate passwords.")
    return 0


def cmd_preflight(_a) -> int:
    from .services import startup
    r = startup.run_all()
    for c in r["checks"]:
        print(f"{c['id']} {c['status']:<8} {c['name']:<38} {c['detail']}")
    print("overall:", r["status"])
    return 0 if r["status"] in ("PASS", "WARN") else 1


def cmd_verify_audit(_a) -> int:
    with session_scope() as db:
        r = audit.verify_chain(db)
    print(json.dumps(r, indent=2))
    return 0 if r["intact"] else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="prism-lab")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("migrate").set_defaults(fn=cmd_migrate)
    sp.add_parser("seed").set_defaults(fn=cmd_seed)
    b = sp.add_parser("bootstrap-admin")
    b.add_argument("--username", default="admin")
    b.add_argument("--output")
    b.add_argument("--force", action="store_true")
    b.set_defaults(fn=cmd_bootstrap_admin)
    d = sp.add_parser("provision-demo-users")
    d.add_argument("--days", type=int, default=14)
    d.add_argument("--output")
    d.set_defaults(fn=cmd_provision_demo)
    sp.add_parser("preflight").set_defaults(fn=cmd_preflight)
    sp.add_parser("verify-audit").set_defaults(fn=cmd_verify_audit)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
