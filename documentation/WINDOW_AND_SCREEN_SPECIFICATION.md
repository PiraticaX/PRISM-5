# Window and Screen Specification

All screens are served by the single-page app. Every module is a route; access is checked twice —
the navigation rail hides modules the role cannot use, and the server enforces the permission on
every API call (denials are audited). Screenshots of the implemented screens are in
`documentation/screenshots/`.

## Shell (all modules)

| Region | Content |
|---|---|
| Top bar | QIRIS mark (home), product name, `LAB-SYNTHETIC` classification label, workspace selector, console selector, connection state (LIVE / STALE / idle), SIM clock, WALL clock (UTC), RUN state, REC state, notifications, system health, fullscreen, help, user name, Lock, Sign out |
| Navigation rail | 22 modules grouped Operate / Data / Research / Evidence / System; collapsible (Alt+N) |
| Status strip (cockpit) | experiment id, state, availability %, measured display frame rate with BELOW EXPECTED RATE warning |
| Lock screen | session lock after inactivity (idle timeout − 5 min on the client; server idle timeout 30 min default) |

## Startup, sign-in

| Screen | Behaviour |
|---|---|
| Startup | Runs the 11 server preflight checks (PF-01 … PF-11) and shows each status; *Continue* is blocked while checks run or if any FAIL |
| Sign in | Username + password; also *request reset* and *redeem one-time reset code* modes; generic failure message; lockout after 5 failures (default) |
| Forced password change | Shown when an account must change its password (e.g. bootstrap administrator) |

## Modules

| # | Module | Route | Permission | Main content |
|---|---|---|---|---|
| 1 | Command Centre | `/` | system.view | platform status, services, preflight, active experiments, compute, storage |
| 2 | PRISM-COCKPIT | `/cockpit` | cockpit.view | PFD (attitude, IAS/ALT tapes, VSI, heading), MFD with 11 pages (FLIGHT, ENVIRONMENT, SENSE, HEALTH, FUEL, E-COP, CONFIDENCE, DATA, SECURITY, SYSTEM, LOGS), 3-D environment, advisories; FLIGHT page carries the autopilot panel (flight.command) |
| 3 | PRISM-CONTROL | `/control` | experiment.control | lifecycle, recording, bookmarks, autopilot flight commands, observed-vs-truth (RESTRICTED), fault tests, subsystem conditions, environment and traffic, event log |
| 4 | PRISM-SENSE | `/sense` | data.view | source table (status, age, last valid value), quality counters, conflicts |
| 5 | PRISM-VITAL | `/vital` | experiment.view | subsystem health grid, trends, performance (tick p95, overruns) |
| 6 | PRISM-TRUST | `/trust` | experiment.view | active advisories, decision receipts (integrity check, review), E-COP, E-COP history |
| 7 | PRISM-SHIELD | `/shield` | crypto.view | algorithm inventory, keys, sign/verify, KEM / hybrid with tamper, test suite, signature records |
| 8 | Synthetic Data Lab | `/data-lab` | data.view | generate, validate, statistics, manifest, review, export; storage calculator |
| 9 | Sensor Catalogue | `/catalogue` | data.view | 91 catalogue items in 35 provisional categories with support status |
| 10 | Data Inspector | `/inspector` | data.view | observation search with 10 validity filters, record detail, rejection reasons; *Run sensor data* panel: export (sensor.export; truth columns need truth.view) and validation report (truth.view) |
| 11 | Fusion Workbench | `/fusion` | research.run | two-sensor scalar fusion methods vs restricted reference |
| 12 | Civilian Navigation | `/navigation` | research.run | fictional town graphs, closures, classical vs QUBO path methods |
| 13 | QIO Benchmarking | `/qio` | research.run | QUBO problem classes, classical and quantum-inspired solvers, comparison |
| 14 | AI/ML Registry | `/models` | model.view | models, versions, training datasets, evaluations, approvals |
| 15 | Experiment Registry | `/experiments` | experiment.view | runs (detail, evidence), compare runs, scenarios (create, validate, approve, revise) |
| 16 | Recording & Replay | `/replay` | experiment.view | frame-accurate replay, play/pause/step, event markers |
| 17 | Audit & Evidence Vault | `/audit` | audit.view / audit.view.own | audit trail, verify hash chain, export, evidence vault |
| 18 | Validation Centre | `/validation` | validation.view | VV-001 … VV-025 matrix from actual test outputs, suite results |
| 19 | Reports | `/reports` | report.view | evidence packages: generate, download, verify |
| 20 | Administration | `/admin` | user.manage | users, sessions, reset requests, security events, role matrix, platform |
| 21 | Settings | `/settings` | any | password change, density, contrast |
| 22 | Documentation | `/docs` | any | this documentation set, rendered in the app |

## Multi-window views

| URL | View | Notes |
|---|---|---|
| `/window/pfd?exp=<id>` | Primary flight display only | opened by *Detach ⧉* in the cockpit |
| `/window/environment?exp=<id>` | 3-D environment | Chase / Top-down camera |
| `/window/mfd?exp=<id>` | MFD pages | |
| `/window/<module>?exp=<id>` | any module (e.g. `control`, `sense`, `vital`, `trust`) | |

Windows share the attached experiment through `BroadcastChannel("prism-lab")` and `localStorage`
(`prism.attached`); `?exp=` binds a detached window explicitly. Each window opens its own
authenticated WebSocket; the server applies the role filter per connection.

## Role visibility

| Element | pilot | controller | engineer | reviewer | admin | visitor |
|---|---|---|---|---|---|---|
| Cockpit | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ (read-only) |
| Truth / fault labels | — | ✓ | ✓ | ✓ | ✓ | — |
| Lifecycle | — | ✓ | ✓ | — | ✓ | — |
| Fault injection | — | ✓ | test workspaces only | — | ✓ | — |
| Full audit trail | own events | own events | own events | ✓ | ✓ | — |
| Administration | — | — | — | — | ✓ | — |
