# Release Notes

## PRISM-LAB 1.1.0 — 2026-12-05 — terrain and resilience expansion

Extends 1.0.0 in place (brief: `PRISM-LAB_SAFE_TERRAIN_AND_RESILIENCE_SIMULATOR_BRIEF.md`). All terrain, weather,
traffic and data are **fictional, procedural and synthetic**. Details: `TERRAIN_RESILIENCE_EXPANSION.md`.

### Added

* **Fictional terrain worlds** (FT-HIGHLANDS-02, FT-COASTAL-PLATEAU-01, FT-RIVERINE-01): seeded, revisioned,
  hashed tile manifests, L0/L1/L2 render quality, conservative safe-clearance envelope.
* **Deterministic weather** with moving cells, fog/haze, orographic cloud, declared sensor impacts and a forecast
  product; pilot sees observations, controller sees the configured reference.
* **Ten synthetic dataset families** on the existing generate / validate / approve / export contract.
* **Generic sensors and navigation**: GNSS/INS estimator with innovation gating and INS coasting, radio altimeter
  with range applicability, neutral civil traffic sensing, RF link quality, ground weather relay.
* **Timing and latency**: per-stage stamps from capture to client render, client timing reports, clock-offset
  estimate, p50/p95/p99 per stage against a 40 ms laboratory budget (a budget, not a claim).
* **Twelve detachable pilot windows**: PFD, 3-D environment, MFD, navigation, terrain awareness, neutral traffic,
  weather, aircraft systems (with health trends), data link, notices, advisories & options, timing & latency.
* **Scenario Safety Controller** (controller only): 10 catalogued, bounded, finite-duration laboratory conditions,
  with preview, audit, idempotent apply, clear and automatic post-condition checks (OBSERVED / NOT_OBSERVED).
* **Situation advisories** in nine categories with evidence class, assumptions, labelled projection, independent
  check and human-reviewed safety options (CONSIDERED / NOT_APPLICABLE / DEFERRED; no execute action). Receipt
  extensions are hashed; option reviews are stored outside the hashed body.
* **Workbenches**: covariance-intersection and conservative-fallback fusion, time-alignment check and clock-skew
  input; route clearance review over fictional terrain (CLEAR / REVIEW / CAUTION).

### Changed

* Database migration `0003_advisory_extensions` (adds `extensions` and `option_reviews` to decision receipts).
* Advisory engine and checker 1.1.0; fusion methods 1.1.0.
* Audit `resource_id` is truncated to 64 characters (fixes failed audit inserts for long URLs).
* Top bar no longer overlaps its status chips at 1366–1700 px widths.
* **Fix:** the audit chain no longer reports broken (startup check PF-04) when the PostgreSQL server time zone is not UTC (for example Homebrew on macOS). Existing audit records verify unchanged.

### Safety boundary

No combat, targeting, weapons, attack, interception, fire control, adversaries, swarms, tactical optimisation or
real-world locations. Enforced by an automated scan (`test_tr_scope_guardrails.py`). Not certified, not
approved, not for operational use.

### Verification

See `TEST_REPORT.md` (Release 1.1 section) and `REQUIREMENTS_TRACEABILITY.md` (Release 1.1 section).

## PRISM-LAB 1.0.0 — 2026-12-05

First complete release of the QIRIS PRISM-LAB laboratory platform.

### Included

* **Simulation:** GRAM-1 fictional generic model (1.0.0), 3 scenarios (SCN-DEMO-01, SCN-DEMO-02,
  SCN-TEST-01), 56 synthetic sources, terrain and neutral traffic, 10 Hz runtime with pause/step.
* **Data assurance:** 7-stage validation pipeline plus consistency checks, 14 laboratory fault tests,
  7 subsystem conditions, observation store including rejected records.
* **Consoles:** PRISM-COCKPIT (PFD, 11-page MFD, 3-D environment), PRISM-CONTROL (truth, faults,
  environment), multi-window detachable views shared across windows.
* **Advisories:** deterministic advisory engine, independent checker, SHA-384 decision receipts,
  reviewer decisions; deterministic E-COP assistant with typed statements.
* **Research:** fusion workbench (6 methods), civilian navigation (3 classical + 2 QUBO methods),
  QIO benchmarking (6 methods, 5 problem classes, 95 % CIs), health-anomaly model governance.
* **Cryptography:** ML-DSA-44/65/87, ML-KEM-768/1024, hybrid KEM-DEM, sealed keystore, signed
  evidence packages, 27-case laboratory suite.
* **Evidence & operations:** recording and replay, run comparison, hash-chained append-only
  audit, RBAC (6 roles / 43 permissions), startup preflight (11 checks), backup/restore scripts,
  reproducible dataset generation, container image, compose stack, offline bundle, AWS demo Terraform.
* **Flying and sensor data:** autopilot flight commands (altitude, airspeed, heading) from the cockpit
  and PRISM-CONTROL; recorded sensor-data export (CSV / Parquet, restricted truth and fault-label
  columns); statistical validation of every noisy source against its declared noise model plus physical
  consistency checks (redundant pairs, altitude vs vertical speed, fuel mass balance) with anomaly
  attribution — catches sub-tolerance conflicts and fuel leaks that live validation does not.
* **Documentation:** 23 documents, generated API and database references, screenshots.

### Verification summary

Backend: 73/73 pytest cases passed (VV-001 … VV-024). Frontend E2E: 24/24 passed (VV-025 and
flows); see TEST_REPORT. Deployment: Docker build, compose, offline install, backup/restore
executed; AWS Terraform NOT RUN.

### Known limitations

See [KNOWN_LIMITATIONS](KNOWN_LIMITATIONS.md) — notably ML-KEM-512 unsupported, reconstructed
catalogue category names, Terraform not executed, ephemeral keystore when no key is configured.

### Upgrade notes

Fresh installation only (schema revision `0001_initial`).
Every copy of the release folder shares the Docker volumes of the compose project `prism-lab`. When
installing a second copy on the same machine, reuse the first copy's `.env`; `scripts/make_env.sh` refuses to
generate new secrets while the database volume exists (see the Administrator Manual, "Local installation").
