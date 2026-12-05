# Test Report

Release PRISM-LAB 1.1.0 (terrain and resilience expansion; 1.0.0 results below are superseded by the 1.1.0 rerun). Every result below comes from an actual execution recorded in `reports/`;
nothing is marked PASS unless it ran. Items that could not run are marked **NOT RUN** with the reason.

## Summary

| Suite | Executed | Passed | Failed | Not run | Output |
|---|---|---|---|---|---|
| Backend verification & validation (pytest, real PostgreSQL 16) | 120 | 120 | 0 | 0 | `reports/backend-junit.xml`, `reports/vv_results.json` |
| Frontend end-to-end (Playwright 1.63, Chromium, against the real running server) | 28 | 28 | 0 | 0 | `reports/e2e-junit.xml`, `reports/e2e-results.json` |
| PQC laboratory suite (in-application) | 27 | 27 | 0 | 0 | `crypto_test_runs` table; PRISM-SHIELD |
| Deployment and tooling checks | 10 | 10 | 0 | 3 | `reports/deployment-tests.md` |
| Performance and resolution measurement | executed | — | — | — | `reports/performance.json` |
| Release 1.1 latency under defined load (TR-26) | executed | — | — | — | `reports/latency_release11.json` |
| Release 1.1 container re-verification (TR-29) | executed | 1 | 0 | 0 | this report, Release 1.1 section |

**VV-001 … VV-025: 25 of 25 cases PASS** (at least one executed test each; none NOT RUN).
**TR-01 … TR-29 (release 1.1): 29 of 29 PASS** — 25 by executed backend tests, plus E2E (TR-15, TR-25), a recorded measurement (TR-26) and an executed container check (TR-29). See the Release 1.1 section.

## How to run

```bash
scripts/run_tests.sh backend     # needs PostgreSQL; uses PRISM_TEST_DATABASE_URL (default local prism_test database)
# E2E: start the server (uvicorn) with a built frontend, provision demo users with --output, then
PRISM_E2E_CREDS=var/e2e-users.json scripts/run_tests.sh e2e
python scripts/vv_report.py      # prints the VV matrix below from the result files
```

The Validation Centre module displays the same results inside the application, read from these files.

## Verification & validation matrix

| VV | Test | Acceptance condition | Backend tests | E2E tests | Overall |
|---|---|---|---|---|---|
| VV-001 | User authentication | Authorised access works | 7/7 PASS | 3/3 PASS | **PASS** |
| VV-002 | Role separation | Unauthorised actions rejected | 9/9 PASS | 2/2 PASS | **PASS** |
| VV-003 | Scenario creation | Configuration persists | 1/1 PASS | — | **PASS** |
| VV-004 | Scenario validation | Invalid configuration detected | 2/2 PASS | — | **PASS** |
| VV-005 | Simulation initialisation | Approved configuration loads | 1/1 PASS | — | **PASS** |
| VV-006 | Dual-console state | Same run identity | 2/2 PASS | 2/2 PASS | **PASS** |
| VV-007 | Pause/resume | Valid transitions | 2/2 PASS | — | **PASS** |
| VV-008 | Recording | Evidence captured | 2/2 PASS | — | **PASS** |
| VV-009 | Missing data | Labelled missing | 3/3 PASS | 1/1 PASS | **PASS** |
| VV-010 | Invalid record | Rejected or quarantined | 2/2 PASS | — | **PASS** |
| VV-011 | Stale observation | Correct status | 1/1 PASS | — | **PASS** |
| VV-012 | Conflicting evidence | Explicit conflict | 2/2 PASS | — | **PASS** |
| VV-013 | Model evaluation | Exact version linked | 1/1 PASS | — | **PASS** |
| VV-014 | Unapproved model | Activation blocked | 1/1 PASS | — | **PASS** |
| VV-015 | QIO comparison | Comparable research results | 2/2 PASS | 1/1 PASS | **PASS** |
| VV-016 | Valid signature | Verification succeeds | 2/2 PASS | 1/1 PASS | **PASS** |
| VV-017 | Modified artifact | Modification rejected | 3/3 PASS | 1/1 PASS | **PASS** |
| VV-018 | Audit recording | Events preserved | 4/4 PASS | 1/1 PASS | **PASS** |
| VV-019 | Replay | Recorded experiment reviewed | 1/1 PASS | 1/1 PASS | **PASS** |
| VV-020 | Backup recovery | Approved test data restored | 1/1 PASS | — | **PASS** |
| VV-021 | Offline operation | Required features without internet | 1/1 PASS | — | **PASS** |
| VV-022 | Service interruption | Failure explicitly reported | 2/2 PASS | — | **PASS** |
| VV-023 | Evidence export | Required manifests included | 1/1 PASS | 1/1 PASS | **PASS** |
| VV-024 | Version verification | Release identifiable | 2/2 PASS | — | **PASS** |
| VV-025 | UI accessibility | Warnings not colour-only | — | 4/4 PASS | **PASS** |

Acceptance conditions are those of the FDD VV table (`reports/vv_definitions.tsv`). VV-025 is
verified by automated E2E accessibility checks (keyboard operation, accessible names on every
interactive control in every module, colour + glyph + text on every status tag, WCAG AA contrast of
text tokens, disabled controls explain why); it is not a manual WCAG audit (KL-33).

### Coverage of §35 testing scope

| Area | Tests |
|---|---|
| Authentication, sessions, lockout, password policy, resets | VV-001 backend (7) + E2E (3) |
| Roles / negative authorisation | VV-002 backend parametrised denials (9) + E2E pilot and visitor |
| Hidden controller truth inaccessible to pilot | `test_dual_console_same_run_identity_and_truth_isolation`, E2E VV-002 pilot test (UI text, snapshot API, fault-results 403, command 403) |
| Scenario & simulation lifecycle, controller permissions | VV-003 … VV-007 |
| Datasets, schema, invalid records, inspection | `test_datasets.py`, VV-009 … VV-012 |
| Model registration and governance | VV-013, VV-014 |
| Research, QIO | VV-015, fusion textbook check, navigation tests |
| Crypto, artifact integrity | VV-016, VV-017, 27-case PQC suite, evidence tamper E2E |
| Audit | VV-018 (chain, DB-enforced append-only, secret scrubbing, own-scope) |
| Recording, replay, reports | VV-008, VV-019, VV-023 |
| Migrations, backup/restore | VV-020 (pg_dump → restore into a fresh DB → audit chain intact); PF-03 schema check |
| Offline | VV-021 (all non-loopback connections blocked) + D-06 offline install |
| Hosted configuration | D-09/D-10 **NOT RUN** (see below); container profile D-01…D-05 executed |
| Service interruption | VV-022 |
| Version verification | VV-024 |

## Backend test cases (actual results)

| Test | Result | Time s |
|---|---|---|
| `test_datasets::test_generate_validate_reproducible[LAB-TEMP]` | PASS | 1.27 |
| `test_datasets::test_generate_validate_reproducible[LAB-PRESS]` | PASS | 0.04 |
| `test_datasets::test_generate_validate_reproducible[LAB-HEALTH]` | PASS | 0.04 |
| `test_datasets::test_generate_validate_reproducible[LAB-VIB]` | PASS | 0.05 |
| `test_datasets::test_generate_validate_reproducible[LAB-IMG]` | PASS | 0.10 |
| `test_datasets::test_generate_validate_reproducible[LAB-EVENT]` | PASS | 0.05 |
| `test_datasets::test_generate_validate_reproducible[LAB-SCALAR]` | PASS | 0.05 |
| `test_datasets::test_generate_validate_reproducible[LAB-TEMP-PAIR]` | PASS | 0.24 |
| `test_datasets::test_generate_validate_reproducible[GRAM1-TELEMETRY]` | PASS | 0.06 |
| `test_datasets::test_fixed_binary_size_exact` | PASS | 0.01 |
| `test_datasets::test_creator_cannot_approve_and_unapproved_not_exported` | PASS | 0.04 |
| `test_datasets::test_reference_truth_restricted` | PASS | 0.02 |
| `test_datasets::test_storage_calculator_handbook_reference` | PASS | 0.02 |
| `test_datasets::test_catalogue_35_categories` | PASS | 0.01 |
| `test_sensor_data::test_flight_command_steers_aircraft_and_is_controlled` | PASS | 4.10 |
| `test_sensor_data::test_sensor_export_csv_parquet_and_truth_restriction` | PASS | 1.62 |
| `test_sensor_data::test_clean_synthetic_data_passes_noise_model_and_physics` | PASS | 0.72 |
| `test_sensor_data::test_validation_detects_and_attributes_injected_anomalies` | PASS | 6.78 |
| `test_vv_access::test_authorised_login_and_me` | PASS | 0.01 |
| `test_vv_access::test_bad_password_generic_message_and_audited` | PASS | 0.15 |
| `test_vv_access::test_unauthenticated_rejected` | PASS | 0.01 |
| `test_vv_access::test_lockout_after_repeated_failures` | PASS | 0.44 |
| `test_vv_access::test_session_lock_unlock` | PASS | 0.26 |
| `test_vv_access::test_password_policy_and_admin_created_user` | PASS | 0.38 |
| `test_vv_access::test_admin_reset_code_flow` | PASS | 0.20 |
| `test_vv_access::test_role_separation[pilot-post-/api/experiments-body0]` | PASS | 0.01 |
| `test_vv_access::test_role_separation[visitor-post-/api/data/datasets-body1]` | PASS | 0.01 |
| `test_vv_access::test_role_separation[pilot-get-/api/audit/verify-None]` | PASS | 0.01 |
| `test_vv_access::test_role_separation[engineer-post-/api/models/versions/HEALTH-ANOMALY:1.0.0/decision-body3]` | PASS | 0.01 |
| `test_vv_access::test_role_separation[admin-post-/api/models/versions/HEALTH-ANOMALY:1.0.0/decision-body4]` | PASS | 0.01 |
| `test_vv_access::test_role_separation[controller-get-/api/admin/users-None]` | PASS | 0.01 |
| `test_vv_access::test_role_separation[reviewer-post-/api/crypto/keys-body6]` | PASS | 0.01 |
| `test_vv_access::test_role_separation[visitor-post-/api/reports/evidence-packages-body7]` | PASS | 0.02 |
| `test_vv_access::test_denials_audited` | PASS | 0.02 |
| `test_vv_backup::test_backup_and_restore` | PASS | 0.53 |
| `test_vv_crypto::test_crypto_suite_all_pass` | PASS | 0.07 |
| `test_vv_crypto::test_sign_verify_roundtrip` | PASS | 0.04 |
| `test_vv_crypto::test_modified_message_and_revoked_key_rejected` | PASS | 0.07 |
| `test_vv_crypto::test_kem_and_hybrid` | PASS | 0.06 |
| `test_vv_crypto::test_evidence_package_manifest_and_tamper_detection` | PASS | 0.51 |
| `test_vv_models::test_unapproved_model_activation_blocked` | PASS | 1.20 |
| `test_vv_models::test_evaluation_linked_to_exact_version_and_governed_activation` | PASS | 0.54 |
| `test_vv_offline::test_core_features_without_internet` | PASS | 0.65 |
| `test_vv_quality::test_missing_data_labelled_missing` | PASS | 0.34 |
| `test_vv_quality::test_missing_never_zero_filled` | PASS | 0.01 |
| `test_vv_quality::test_invalid_records_rejected_and_quarantined` | PASS | 0.16 |
| `test_vv_quality::test_stale_observation_status` | PASS | 0.23 |
| `test_vv_quality::test_conflicting_evidence_explicit` | PASS | 0.40 |
| `test_vv_quality::test_signature_calibration_duplicate_faults` | PASS | 0.59 |
| `test_vv_quality::test_service_interruption_reported` | PASS | 0.42 |
| `test_vv_quality::test_crypto_service_interruption` | PASS | 0.16 |
| `test_vv_quality::test_fuel_estimates_labelled` | PASS | 0.01 |
| `test_vv_quality::test_availability_bounded_and_counts_consistent` | PASS | 0.89 |
| `test_vv_research::test_qio_comparison_comparable` | PASS | 6.12 |
| `test_vv_research::test_qio_input_validation` | PASS | 0.04 |
| `test_vv_research::test_navigation_classical_agree_and_revision` | PASS | 0.78 |
| `test_vv_research::test_fusion_workbench` | PASS | 0.12 |
| `test_vv_runtime::test_dual_console_same_run_identity_and_truth_isolation` | PASS | 0.42 |
| `test_vv_runtime::test_ws_rejects_missing_or_bad_auth` | PASS | 0.02 |
| `test_vv_runtime::test_lifecycle_transitions` | PASS | 0.89 |
| `test_vv_runtime::test_idempotency_key` | PASS | 0.04 |
| `test_vv_runtime::test_recording_evidence_and_replay` | PASS | 0.61 |
| `test_vv_runtime::test_storage_fault_reported_not_hidden` | PASS | 0.51 |
| `test_vv_scenarios::test_scenario_creation_persists` | PASS | 0.06 |
| `test_vv_scenarios::test_invalid_configuration_detected_not_repaired` | PASS | 0.08 |
| `test_vv_scenarios::test_demo_workspace_requires_approved_and_separation_of_duties` | PASS | 0.06 |
| `test_vv_scenarios::test_initialisation_loads_approved_configuration` | PASS | 0.19 |
| `test_vv_zz_audit::test_audit_chain_intact_and_events_preserved` | PASS | 0.08 |
| `test_vv_zz_audit::test_audit_append_only_enforced_by_database` | PASS | 0.01 |
| `test_vv_zz_audit::test_audit_scrubs_secrets` | PASS | 0.09 |
| `test_vv_zz_audit::test_own_audit_scope` | PASS | 0.10 |
| `test_vv_zz_audit::test_version_identifiable` | PASS | 0.04 |
| `test_vv_zz_audit::test_startup_preflight_real_checks` | PASS | 0.59 |

## End-to-end test cases (actual results)

| Spec | Test | Result | Time s |
|---|---|---|---|
| a11y.spec.ts | VV-025 sign-in is fully keyboard operable | PASS | 0.5 |
| a11y.spec.ts | VV-025 every interactive control on every module has an accessible name; statuses carry text and glyph | PASS | 17.6 |
| a11y.spec.ts | VV-025 body and muted text meet WCAG AA contrast on the application surfaces | PASS | 0.8 |
| a11y.spec.ts | VV-025 disabled actions explain why they are disabled | PASS | 1.6 |
| access.spec.ts | VV-001 startup preflight runs real checks before sign-in | PASS | 0.5 |
| access.spec.ts | VV-001 wrong password is rejected without revealing which field was wrong | PASS | 0.5 |
| access.spec.ts | VV-001 valid sign-in reaches the Command Centre; sign-out ends the session | PASS | 1.6 |
| access.spec.ts | VV-002 pilot: no controller navigation, guarded route, and no truth in the UI or API | PASS | 3.2 |
| access.spec.ts | VV-002 visitor cannot reach audit or administration | PASS | 0.9 |
| modules.spec.ts | all 22 modules render for the engineer with no console errors, crashes, NaN or server errors | PASS | 21.8 |
| modules.spec.ts | Fusion workbench run from the UI produces a stored, labelled result | PASS | 0.8 |
| modules.spec.ts | VV-015 navigation and QIO comparisons render with classical baselines | PASS | 2.3 |
| modules.spec.ts | Security: PRISM-SHIELD shows key metadata but never private key material | PASS | 2.5 |
| modules.spec.ts | documentation module lists and renders the product documents | PASS | 1.5 |
| operations.spec.ts | VV-006 dual-console state: controller sees live instruments and reference truth for a running experiment | PASS | 5.1 |
| operations.spec.ts | VV-009 fault injected from PRISM-CONTROL appears as a degraded / unavailable observation, never zero | PASS | 2.8 |
| operations.spec.ts | E-COP: pilot asks and receives typed statements from the deterministic engine | PASS | 1.6 |
| operations.spec.ts | VV-006 detached PFD window opens bound to the same experiment | PASS | 3.1 |
| operations.spec.ts | VV-019 recorded run replays: Play advances the replay position | PASS | 8.4 |
| operations.spec.ts | VV-016 VV-017 VV-023 exported evidence package verifies VALID; a modified copy is detected as INVALID | PASS | 2.4 |
| operations.spec.ts | VV-018 reviewer verifies the audit hash chain from the UI | PASS | 2.1 |
| simulation.spec.ts | flight commands from PRISM-CONTROL steer the simulated aircraft | PASS | 5.6 |
| simulation.spec.ts | pilot can select autopilot targets in the cockpit; visitor cannot | PASS | 4.1 |
| simulation.spec.ts | Data Inspector validates the run's synthetic sensor data and exports it | PASS | 6.2 |

| # | Check | Executed | Result | Evidence |
|---|---|---|---|---|
| D-01 | `docker build -f deployment/docker/Dockerfile` | 2026-12-04 22:29Z | PASS | image `prism-lab:1.0.0` (975 MB), non-root uid 10001 |
| D-02 | `docker compose up` (db + app) | 2026-12-04 | PASS | container healthy; `/api/system/health` ok; preflight 11/11 PASS, PF-06 keystore PERSISTENT |
| D-03 | `docker compose run --rm app provision-demo-users` + API smoke | 2026-12-04 | PASS | sign-in; experiment create → validate → initialise → start → RUNNING with IAS VALID; pilot snapshot has no `controller` block; stop 200; crypto test suite 200 |
| D-04 | Container log scan for `password|token|BEGIN PRIVATE` | 2026-12-04 | PASS | 0 matches |
| D-05 | `pg_dump` from the db container | 2026-12-04 | PASS | custom-format dump with 42 table-data entries |
| D-06 | Offline install: images removed from engine, loaded from bundle tarballs, `compose up --no-build --pull never` via `install_offline.sh` | 2026-12-04 | PASS | checksums verified; preflight overall PASS 11/11 |
| D-07 | `scripts/backup.sh` → `scripts/restore.sh --yes` against the test database | 2026-12-04 | PASS | SHA-384 sums OK; restore OK; audit chain verified intact (253 events) |
| D-08 | `scripts/generate_datasets.py --all --verify` | 2026-12-05 | PASS | 9/9 families byte-reproducible |
| D-09 | `terraform validate` / `plan` (infrastructure/aws) | — | **NOT RUN** | the build environment's tool policy refused execution of a downloaded Terraform binary; no AWS account available. HCL syntax parsed with python-hcl2: 4/4 `.tf` files parse |
| D-10 | AWS deployment (apply, ALB, SSM) | — | **NOT RUN** | no AWS account in scope |
| D-11 | Physical air-gapped host install | — | **NOT RUN** | only simulated by removing images and forbidding pulls (D-06) |
| D-12 | Final-code image rebuild + fresh database: `compose up db` → `run app migrate` → `run app provision-demo-users` (before the app ever started) → `up app` → preflight → log scan | 2026-12-05 | PASS | image `prism-lab:1.0.0` (913 MB), uid 10001; migrate seeds reference data; 5 demo accounts; container healthy; preflight 11/11 PASS; 0 secret-pattern matches in logs |
| D-13 | Clean terminal install from the release ZIP (no Docker), per README §Quick start: new database role and database, venv + `pip install`, `migrate`, `bootstrap-admin`, `provision-demo-users`, `npm ci && npm run build`, `uvicorn` | 2026-12-05 | PASS | first attempt FAILED at `bootstrap-admin` (roles not seeded) → fixed (`migrate` seeds); re-run: preflight 11/11 PASS, experiment RUNNING, availability 99.4–99.9 %, pilot snapshot without controller truth, pilot stop → 403 |

## Performance

Measured 2026-12-05T02:43:30.873Z on 4 CPU (Intel(R) Xeon(R) Processor @ 2.10GHz), 16869 MB RAM, linux 6.18.44-fc-v1252. Workload: one running SCN-DEMO-01 experiment at 10 Hz with recording; single browser client; server and browser on the same host. Raw data: `reports/performance.json` (regenerate with `frontend/scripts/measure_performance.mjs`).

| Metric | Value (MEASURED) |
|---|---|
| Runtime tick (10 Hz) mean / p95 | 2.37 ms / 3.73 ms |
| Tick jitter p95 | 0.23 ms |
| Tick overruns during the measurement run | 1 |
| Server process RSS | 365 MB |
| API `GET snapshot` p50 / p95 (n = 40) | 6.6 / 11.1 ms |
| API `GET system/status` p50 / p95 | 5.1 / 7.6 ms |
| API `GET observations?limit=200` p50 / p95 | 5.7 / 9.6 ms |
| Cockpit browser animation frames (headless, software rendering) | 58 frames/s |
| Cockpit telemetry display rate (status strip) | DISPLAY 10.0 Hz |
| Shell ready after navigation, range over 25 page loads | 84–569 ms |
| Horizontal overflow at 1920×1080, 2560×1440, 3840×2160, 3440×1440 (ultrawide), 1600×1000 | 0 of 25 page/viewport combinations |

These are laboratory measurements on one host; they are not real-time guarantees.
## Release 1.1 — terrain and resilience expansion (executed 2026-12-05)

Environment: Python 3.13, PostgreSQL 16, Node 22, Playwright Chromium, 4-CPU build container. Backend 120/120 in
101 s (`reports/backend-junit.xml`); E2E 28/28 in 121 s (`reports/e2e-results.json`). Per-requirement evidence is
in `REQUIREMENTS_TRACEABILITY.md`, "Release 1.1".

| New test file | Tests | Result | Covers |
|---|---|---|---|
| `backend/tests/test_tr_world.py` | terrain regeneration ×3, legacy terrains, biomes, safe-clearance envelope, tile manifests, LOD budgets, revisions, weather ×2, families, dataset contract ×10 | PASS | TR-01…09 |
| `backend/tests/test_tr_situation.py` | navigation consistency, GNSS withheld / INS coast, radio altimeter, INS drift bound, live fusion, terrain projection, traffic, latency, frame isolation + timing endpoints, weather view, scenario validation, health trends | PASS | TR-06, 07, 10–13, 16, 19–21 |
| `backend/tests/test_tr_safety_controller.py` | catalogue bounds and restriction, preview rejection, apply / idempotency / post-conditions / clear / audit, advisory options review + receipt integrity, role-filtered replay | PASS (5/5) | TR-16, 17, 18, 22, 23, 28 |
| `backend/tests/test_tr_workbench.py` | CI and conservative fallback, time alignment, fusion API with clock skew (generates its own LAB-TEMP-PAIR dataset), route safety, catalogue entries, QIO measured memory | PASS (6/6) | TR-14, 20, 27 |
| `backend/tests/test_tr_scope_guardrails.py` | prohibited-concept scan of code, fixtures, labels and docs; scanner self-test | PASS | TR-24 |
| `backend/tests/test_vv_models.py` (extended) | governed rollback re-activates an approved version, audited `model.rollback` | PASS | TR-27 |
| `frontend/e2e/release11.spec.ts` | 9 new pilot windows (live status bar, accessible names, text+glyph statuses, no controller data, Safety Controller route refused for pilot); controller preview / apply / OBSERVED / out-of-bounds REJECTED; pilot option review (no execute action); route clearance CAUTION | PASS (4/4) | TR-15, 16, 17, 18, 20, 25 |

### Latency under defined load (TR-26)

Load: one SCN-TERRAIN-01 run at 10 Hz with recording; one browser with the cockpit and three detached pilot windows
(4 clients posting timing reports); 30 s after a 5 s warm-up; server and browser on one host. Measured p95:

| Stage | p95 (ms) |
|---|---|
| capture → ingest | 3.8 |
| ingest → validated | 0.07 |
| validated → fusion | 1.6 |
| fusion → send | 8.5 |
| total server | 10.1 |
| transport (client-measured) | 30.7 |
| render (client-measured) | 3.0 |
| **end-to-end** | **31.5 — WITHIN the 40 ms laboratory budget** (a budget, not a claim) |

Pilot snapshot API: p50 14.1 ms, p95 30.2 ms, max 297 ms (n = 112). Limitations: KL-35.

### Container re-verification (TR-29)

`docker build` of `deployment/docker/Dockerfile` → `prism-lab:1.1.0` (919 MB). Run against a fresh PostgreSQL
database: migrations `0001 → 0002 → 0003` applied, preflight PASS, `/api/system/version` 1.1.0, safety-controller
catalogue 200 for controller and 403 for pilot, route safety 200 (CAUTION at 1500 m). Compose stack, offline bundle
and AWS were not re-run for 1.1 (KL-36, KL-30).

### Defects found and fixed in release 1.1 testing

| Defect | Fix |
|---|---|
| Guardrail scan flagged the safety-controller docstring | Reworded as an explicit exclusion statement |
| Receipt integrity mismatch after option reviews | `extensions` hashed; option reviews stored outside the hashed body |
| Audit insert failed for URLs longer than 64 characters (pre-existing) | `resource_id` truncated to 64 characters |
| Time-alignment lag detection unreliable with first differences | Cross-correlation of detrended levels, signal threshold 0.5 |
| Navigation estimate over-confident | GNSS time alignment, each fix fused once, INS noise 2σ² |
| Fusion API test skipped when no dataset existed | Test now generates its own LAB-TEMP-PAIR dataset |
| Independent-check detail printed unrounded floats | Rounded to stated precision |
| Top bar status chips overlapped at 1600 px | Items no longer shrink; wall clock hidden below 1700 px |
| Audit chain reported broken (PF-04 FAIL) on PostgreSQL servers whose time zone is not UTC, e.g. Homebrew on macOS: the hash used the timestamp as returned in the session time zone | Hash uses the UTC timestamp; every database session is pinned to UTC; regression test verifies under Asia/Kolkata and America/Los_Angeles |

## NOT RUN — with reasons

| Item | Reason |
|---|---|
| `terraform validate` / `plan` / `apply` for the AWS profile | Tool policy in the build environment refused execution of a downloaded Terraform binary; no AWS account in scope. Syntax parsed only. |
| AWS hosted deployment end-to-end | No AWS account in scope. |
| Installation on a physical air-gapped host | Simulated in the build environment (images removed, pulls forbidden). |
| Cross-browser E2E (Firefox, WebKit) and screen-reader testing | Only Chromium is installed in the build environment. |

## Defects found and fixed during testing

* `/api/docs` collided with the OpenAPI explorer path → in-app documentation moved to `/api/library`.
* Password-policy hints in the UI overstated the policy → corrected to the enforced rule.
* REC indicator used the critical style for normal recording → now an accent "ON · n% frames" tag.
* Top-bar subtitle wrapped and clipped at 1600 px → hidden below 1840 px, no wrapping.
* PFD drawn vertically centred leaving a blank band → top-aligned.
* E2E suite exceeded the server's per-IP sign-in rate limit (20/min, working as designed) → tests reuse one session per user.
* **Live events emitted between ticks were dropped:** events from API calls (flight commands, traffic, bookmarks) were cleared at the start of the next tick before any frame carried them, so the live event log missed them (they were still persisted). Now cleared only after a frame has carried them; found by the new flight-command E2E test.
* **New UI labels collided with an existing test locator** (`/^Target/`): autopilot inputs renamed *Autopilot …*.
* **Fresh install:** `bootstrap-admin` failed on a new database because reference data (roles) was only seeded at first server start → `migrate` now seeds reference data. Found by a clean terminal install from the release ZIP.
* **Availability above 100 %:** each source's first record at t = 0 was not counted as expected → expected records now count scheduled emission slots; regression test `test_availability_bounded_and_counts_consistent`.
* Restore script mis-handled a storage directory not named `storage` → fixed and re-tested.
