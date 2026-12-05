"""Idempotent reference-data bootstrap. Creates NO login-capable accounts (see app.cli for controlled provisioning)."""
from __future__ import annotations

import secrets

from sqlalchemy.orm import Session

from . import APP_VERSION
from .config import ensure_dirs, settings
from .models import (DeploymentVersion, FaultTestCase, Permission, Role, RolePermission, Scenario, ScenarioVersion, User, Workspace,
                     utcnow)
from .rbac import PERMISSIONS, ROLE_PERMISSIONS, ROLES
from .security import hash_password
from .services import catalogue, crypto, models_registry, terrain_svc
from .services.experiments import config_hash
from .simulation.faults import FAULT_TEST_CASES
from .simulation.scenario_defaults import default_config, validate_config

SYSTEM_USER = "USR-SYSTEM"
WORKSPACES = [("WS-DEMO", "Demonstration workspace", "demonstration", "Approved scenarios for live demonstrations. Engineers cannot inject faults here."),
              ("WS-TEST", "Laboratory test workspace", "test", "Fault-test and verification runs. Engineers may inject laboratory faults."),
              ("WS-RESEARCH", "Research workspace", "research", "Datasets, models and research benchmarks.")]


def _scenarios() -> list[tuple[str, str, str, str, dict]]:
    base = default_config()
    short = default_config()
    short["duration_s"] = 600
    coastal = default_config()
    coastal["seed"] = 20261205
    coastal["environment"].update({"terrain": "FT-COASTAL-02", "turbulence": "moderate", "precipitation": "light", "visibility_km": 6.0,
                                   "wind_speed_kt": 22.0})
    return [("SCN-DEMO-01", "WS-DEMO", "Generic training sortie (GRAM-1)", "Climb, cruise, turns and descent over fictional highland terrain.", base),
            ("SCN-DEMO-02", "WS-DEMO", "Coastal transit, moderate turbulence", "Fictional coastal terrain with light precipitation.", coastal),
            ("SCN-TEST-01", "WS-TEST", "Fault-test baseline", "Shorter run used for laboratory fault-injection verification.", short)]


def seed(db: Session) -> None:
    ensure_dirs()
    for name, (disp, desc) in ROLES.items():
        if db.get(Role, name) is None:
            db.add(Role(name=name, display_name=disp, description=desc))
    for name, desc in PERMISSIONS.items():
        if db.get(Permission, name) is None:
            db.add(Permission(name=name, description=desc))
    db.flush()
    existing = {(rp.role_name, rp.permission_name) for rp in db.query(RolePermission).all()}
    wanted = {(r, p) for r, ps in ROLE_PERMISSIONS.items() for p in ps}
    for r, p in wanted - existing:
        db.add(RolePermission(role_name=r, permission_name=p))
    for r, p in existing - wanted:
        db.query(RolePermission).filter_by(role_name=r, permission_name=p).delete()
    if db.get(User, SYSTEM_USER) is None:
        db.add(User(id=SYSTEM_USER, username="system", display_name="PRISM-LAB system", role_name="admin", status="disabled",
                    password_hash=hash_password(secrets.token_urlsafe(48)), must_change_password=False))
    for wid, name, kind, desc in WORKSPACES:
        if db.get(Workspace, wid) is None:
            db.add(Workspace(id=wid, name=name, kind=kind, description=desc))
    db.flush()
    for sid, wid, name, desc, cfg in _scenarios():
        if db.get(Scenario, sid) is None:
            db.add(Scenario(id=sid, name=name, description=desc, workspace_id=wid, author_id=SYSTEM_USER))
            db.flush()
            rep = validate_config(cfg)
            db.add(ScenarioVersion(id=f"{sid}-R1", scenario_id=sid, revision=1, status="approved", config=cfg, config_hash=config_hash(cfg),
                                   validation_report=rep, author_id=SYSTEM_USER, approved_by=SYSTEM_USER, approved_at=utcnow()))
    for fc in FAULT_TEST_CASES:
        if db.get(FaultTestCase, fc["id"]) is None:
            db.add(FaultTestCase(**{k: fc[k] for k in ("id", "category", "name", "description", "default_intensity", "default_duration_s",
                                                       "target_kind", "expected_detection")}))
    db.commit()
    catalogue.seed(db)
    terrain_svc.seed_builtin(db)
    models_registry.bootstrap(db)
    crypto.ensure_lab_signing_key(db)
    dv = db.query(DeploymentVersion).filter_by(application_version=APP_VERSION, build_id=settings.build_id,
                                              environment=settings.environment).first()
    if dv is None:
        db.add(DeploymentVersion(application_version=APP_VERSION, build_id=settings.build_id, environment=settings.environment,
                                 profile=settings.deployment_profile, schema_revision="0002_terrain_revisions",
                                 components={"backend": APP_VERSION, "simulation": "GRAM-1 1.0", "advisory_rules": "1.0.0",
                                             "fixtures": "1.2.0"}))
    else:
        dv.last_seen_at = utcnow()
    db.commit()
