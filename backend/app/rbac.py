"""Role-based access control matrix (FDD §58), enforced server-side by `require()`.

'Policy' entries in the FDD are resolved conservatively here and documented in
SECURITY_ARCHITECTURE.md. 'Delete protected evidence' is granted to nobody: protected
evidence is immutable in this release.
"""
from __future__ import annotations

ROLES: dict[str, tuple[str, str]] = {
    "pilot": ("Pilot-console user", "Operates PRISM-COCKPIT; sees validated observations and advisories only."),
    "controller": ("Simulation controller", "Runs scenarios, injects laboratory faults, sees reference truth."),
    "engineer": ("Research engineer", "Builds scenarios, datasets, models and research runs; faults in test workspaces only."),
    "reviewer": ("Scientist / reviewer", "Inspects evidence, reviews receipts, approves or rejects models and datasets."),
    "admin": ("Administrator", "Manages users, roles, services and releases."),
    "visitor": ("Read-only demonstration visitor", "Views non-restricted dashboards; no truth, audit or exports."),
}

PERMISSIONS: dict[str, str] = {
    "cockpit.view": "Open PRISM-COCKPIT and live instrument views",
    "experiment.view": "View experiments, timelines and results",
    "experiment.create": "Create experiments from scenario versions",
    "experiment.control": "Change experiment lifecycle state (start/pause/stop/step/reset)",
    "experiment.bookmark": "Add timeline bookmarks",
    "experiment.archive": "Archive completed experiments",
    "scenario.view": "View scenarios and versions",
    "scenario.edit": "Create and modify draft scenarios",
    "scenario.approve": "Approve scenario revisions (makes them immutable)",
    "environment.control": "Change synthetic environmental conditions during a run",
    "flight.command": "Select autopilot targets (altitude, speed, heading) for the simulated aircraft",
    "sensor.export": "Export a run's recorded sensor data (truth columns additionally need truth.view)",
    "fault.inject": "Inject laboratory fault tests in any workspace",
    "fault.inject.test": "Inject laboratory fault tests in test workspaces only",
    "truth.view": "View hidden simulation reference truth and fault labels",
    "terrain.edit": "Create fictional terrain world revisions (procedural presets)",
    "advisory.acknowledge": "Acknowledge advisories (does not resolve the condition)",
    "receipt.review": "Review decision receipts",
    "data.view": "View catalogue, datasets and observation inspector",
    "data.view.invalid": "Inspect quarantined / invalid records",
    "dataset.register": "Generate and register synthetic datasets",
    "dataset.approve": "Approve datasets (immutable thereafter)",
    "dataset.export": "Export datasets and observation metadata",
    "research.run": "Run fusion, navigation and QIO research jobs",
    "navigation.edit": "Modify benign navigation graph conditions",
    "model.view": "View the model registry",
    "model.train": "Build training datasets and register candidate models",
    "model.evaluate": "Run model evaluations",
    "model.approve": "Approve or reject model versions",
    "model.activate": "Activate approved model versions / rollback",
    "crypto.view": "View cryptographic metadata and test history",
    "crypto.verify": "Verify laboratory artifacts",
    "crypto.manage": "Generate, sign with, revoke and retire laboratory keys",
    "crypto.test": "Run the cryptographic validation suite",
    "audit.view": "View the full audit trail",
    "audit.view.own": "View own audit events",
    "audit.export": "Export audit extracts",
    "report.generate": "Generate reports and evidence packages",
    "report.view": "View and download reports",
    "validation.view": "View validation centre",
    "validation.run": "Run in-application acceptance checks",
    "system.view": "View system health and observability",
    "user.manage": "Manage users, roles and password resets",
    "admin.config": "Administrative configuration and backups",
}

_ALL_VIEW = {"cockpit.view", "experiment.view", "scenario.view", "data.view", "model.view", "crypto.view",
             "validation.view", "system.view", "report.view"}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "visitor": {"cockpit.view", "experiment.view", "scenario.view", "data.view", "model.view", "crypto.view",
                "validation.view", "system.view"},
    "pilot": {"cockpit.view", "experiment.view", "experiment.bookmark", "advisory.acknowledge", "data.view", "flight.command",
              "system.view", "audit.view.own", "crypto.view"},
    "controller": _ALL_VIEW | {"experiment.create", "experiment.control", "experiment.bookmark", "scenario.edit",
                               "flight.command", "sensor.export",
                               "environment.control", "fault.inject", "truth.view", "advisory.acknowledge",
                               "data.view.invalid", "audit.view.own", "crypto.verify", "research.run"},
    "engineer": _ALL_VIEW | {"experiment.create", "experiment.control", "experiment.bookmark", "experiment.archive",
                             "flight.command", "sensor.export",
                             "scenario.edit", "environment.control", "fault.inject.test", "truth.view",
                             "data.view.invalid", "dataset.register", "dataset.export", "research.run",
                             "navigation.edit", "terrain.edit", "model.train", "model.evaluate", "model.activate", "crypto.verify",
                             "crypto.manage", "crypto.test", "audit.view.own", "report.generate", "validation.run"},
    "reviewer": _ALL_VIEW | {"truth.view", "receipt.review", "sensor.export", "data.view.invalid", "dataset.approve", "dataset.export",
                             "research.run", "model.evaluate", "model.approve", "scenario.approve", "crypto.verify",
                             "crypto.test", "audit.view", "audit.export", "report.generate", "validation.run",
                             "experiment.bookmark"},
    "admin": _ALL_VIEW | {"experiment.create", "experiment.control", "experiment.bookmark", "experiment.archive",
                          "flight.command", "sensor.export",
                          "scenario.edit", "environment.control", "fault.inject", "truth.view", "data.view.invalid",
                          "dataset.register", "dataset.export", "research.run", "navigation.edit", "terrain.edit", "model.train",
                          "model.evaluate", "model.activate", "crypto.verify", "crypto.manage", "crypto.test",
                          "audit.view", "audit.export", "report.generate", "validation.run", "user.manage",
                          "admin.config"},
}


def permissions_for(role: str) -> set[str]:
    return set(ROLE_PERMISSIONS.get(role, set()))


def has(role: str, perm: str) -> bool:
    return perm in ROLE_PERMISSIONS.get(role, set())
