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
  audit, RBAC (6 roles / 41 permissions), startup preflight (11 checks), backup/restore scripts,
  reproducible dataset generation, container image, compose stack, offline bundle, AWS demo Terraform.
* **Documentation:** 23 documents, generated API and database references, screenshots.

### Verification summary

Backend: 68/68 pytest cases passed (VV-001 … VV-024). Frontend E2E: see TEST_REPORT for the run
included in this release. Deployment: Docker build, compose, offline install, backup/restore
executed; AWS Terraform NOT RUN.

### Known limitations

See [KNOWN_LIMITATIONS](KNOWN_LIMITATIONS.md) — notably ML-KEM-512 unsupported, reconstructed
catalogue category names, Terraform not executed, ephemeral keystore when no key is configured.

### Upgrade notes

Fresh installation only (schema revision `0001_initial`).
