# Release Notes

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
