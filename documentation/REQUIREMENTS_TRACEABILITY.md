# Requirements Traceability Matrix

Release 1.0.0. Each row maps a requirement from the master instructions (§) or the FDD VV table to the
implementation that meets it, the test that verifies it, the status, and any accepted limitation (KL-nn, see
`KNOWN_LIMITATIONS.md`). Test names are pytest functions in `backend/tests/` (**BE**) or Playwright
specs in `frontend/e2e/` (**E2E**); results are in `TEST_REPORT.md`.

Status: **MET** = implemented and verified by an executed test · **MET (inspection)** = implemented,
verified by review/execution outside an automated test · **PARTIAL** = implemented with a stated limitation ·
**NOT RUN** = cannot be executed in the build environment (reason given).

## Absolute rules (§4) and constraints

| § | Requirement | Implementation | Verification | Status | KL |
|---|---|---|---|---|---|
| 4.1–4.3 | No static frontend, no fake endpoints, no hardcoded telemetry | Every view reads the FastAPI API / WebSocket; telemetry is produced by the GRAM-1 simulation (`backend/app/simulation/`) | E2E `modules.spec` (all 22 modules load from the live server); BE runtime tests | MET | |
| 4.4–4.5 | No fabricated results; no random confidence | Research jobs run NumPy/SciPy code and store their outputs; confidences are computed (QIO 95 % CI via t-distribution); no `random` used for displayed confidence | BE `test_vv_research.py`; `test_fusion_workbench` | MET | |
| 4.6–4.8, 4.20 | No quantum advantage, aircraft readiness, DRDO or accreditation claims | Wording in UI and docs; disclaimers on QIO and SHIELD pages | Inspection; doc review §40 | MET (inspection) | KL-02, KL-03, KL-04 |
| 4.9–4.10 | No dead buttons / placeholders | Disabled controls carry a reason (`title`/`aria-describedby`) | E2E VV-025 disabled-reason test; module sweep | MET | |
| 4.11 | No exposure of credentials / private keys | Keys sealed in keystore, never returned by API; audit scrubbing; tokens stored as SHA-384 hashes | BE `test_audit_scrubs_secrets`; E2E Shield has no private-key fields; D-04/D-12 log scans | MET | KL-16 |
| 4.12 | Logo not a watermark; used unmodified | `Logo.tsx` renders the supplied asset with intrinsic aspect ratio; PF-10 checks asset SHA-256 | Preflight PF-10; screenshots | MET | |
| 4.13 | No cyberpunk effects | Tactical Monochrome V2.0 tokens; no glow/scanlines | Inspection, screenshots | MET (inspection) | |
| 4.14 | No external AI services | E-COP deterministic engine; models trained locally | BE `test_core_features_without_internet` (VV-021) | MET | KL-18 |
| 4.15 | No weapons / engagement / targeting / swarms | Scope limited to flight, health, sensing, navigation research on a fictional aircraft; no such features exist | Inspection | MET (inspection) | |
| 4.16 | No unrestricted online self-modification | Models registered → evaluated → approval requested → approved by a different user → activated | BE `test_unapproved_model_activation_blocked`, `test_evaluation_linked_to_exact_version_and_governed_activation` | MET | |
| 4.17 | Failures not hidden | Experiment FAILED state with reason; storage fault surfaced; service interruption reported | BE `test_storage_fault_reported_not_hidden`, `test_service_interruption_reported` | MET | KL-19 |
| 4.18–4.19 | Data type labels; synthetic never presented as real | Every value tagged SIMULATED_OBSERVATION / DERIVED / ESTIMATED / PREDICTED; datasets marked SYNTHETIC | BE `test_fuel_estimates_labelled`; E2E VV-025 tag test | MET | KL-01 |
| constraint | Pilot cannot see controller truth / fault labels | Snapshot projection by permission (`truth.view`); WS role filtering | BE `test_dual_console_same_run_identity_and_truth_isolation`; E2E VV-002 pilot test | MET | |
| constraint | No secrets in repo or ZIP | `.env.example` without values; `*_creds.json`, `.env` git-ignored and excluded from ZIP | ZIP content scan (release step) | MET (inspection) | |

## Product sections

| § | Requirement | Implementation | Verification | Status | KL |
|---|---|---|---|---|---|
| 5 | Brand identity | `/brand` assets as supplied; `Logo.tsx` | PF-10; screenshots | MET | |
| 6 | Tactical Monochrome V2.0, typography, geometry | `frontend/src/styles/app.css` tokens; `UI_DESIGN_SYSTEM.md` | E2E contrast test (VV-025) | PARTIAL | KL-17 |
| 7 | Real startup sequence (10 checks) | `services/startup.py` PF-01…PF-11; boot screen shows each real result | BE `test_startup_preflight_real_checks`; D-02/D-06/D-12 preflight 11/11 | MET | |
| 8 | Authentication & user management | `routers/auth.py`, `security.py`, `rbac.py` (6 roles, 43 permissions), lockout, reset codes, session lock | BE `test_vv_access.py` (9); E2E `access.spec` (5) | MET | KL-21 |
| 9 | 22 workspace modules | `frontend/src/pages/*.tsx` (21 pages, Experiments includes Registry + Compare) | E2E "all 22 modules" test | MET | |
| 10 | Multi-window architecture | `/window/:view` route; detached PFD, MFD, Control, Sense views share run via WS | E2E VV-006 detached PFD test | MET | |
| 11 | PRISM-COCKPIT (header, PFD, 3-D environment, MFD tabs) | `Cockpit.tsx`, `instruments/Pfd.tsx`, `Environment3D.tsx` (Three.js) | E2E VV-006; screenshots | MET | KL-15 |
| 11/15 | Fly the simulated aircraft (autopilot targets) | `model.set_command`, `runtime.set_flight_command`, `POST /experiments/{id}/flight-command`, `FlightCommand` panel in Cockpit + Control | BE `test_flight_command_steers_aircraft_and_is_controlled`; E2E flight-command tests | MET | KL-25 |
| 12 | Health & fuel monitoring | `Vital.tsx`; fuel predictions labelled ESTIMATED/PREDICTED; health models | BE `test_fuel_estimates_labelled` | MET | KL-23 |
| 13 | Electronic Co-Pilot | `services/ecop.py` intents with evidence; unknown → UNAVAILABLE | E2E E-COP test | PARTIAL | KL-18 |
| 14 | Decision receipts | `services/ecop.py`, `routers/ecop.py`, receipts table; shown in Trust | E2E E-COP test (receipt recorded) | MET | |
| 15 | PRISM-CONTROL controller | `Control.tsx`; lifecycle state machine; fault injection (14 cases); truth view | BE `test_lifecycle_transitions`, `test_idempotency_key`; E2E VV-009 | MET | KL-12 |
| 16 | Engineering Command Centre | `CommandCentre.tsx` (live runs, services, recent audit) | E2E module sweep | MET | |
| 17 | Synthetic Data Laboratory | `services/datasets.py`, `synthetic/`; 9 families, Parquet, approvals | BE `test_datasets.py`; D-08 reproducibility | MET | KL-01 |
| 18 | Data volume & storage calculator | `services/storage_calc.py` | BE `test_storage_calculator_handbook_reference`, `test_fixed_binary_size_exact` | MET | |
| 19 | Sensor catalogue | `services/catalogue.py` (91 items / 35 categories) | BE `test_catalogue_35_categories` | PARTIAL | KL-11 |
| 20 | Sensor-fusion research | `research/fusion.py` (inverse-variance, random-walk Kalman, mean/median baselines, assumption checks, textbook check) | BE `test_fusion_workbench`; E2E fusion test | MET | |
| 17/21 | Recorded sensor data: export and validation of synthetic data | `services/sensor_data.py`, restricted `truth.jsonl` stream, export (CSV/Parquet) and validate endpoints, Data Inspector *Run sensor data* panel | BE `test_sensor_export_csv_parquet_and_truth_restriction`, `test_clean_synthetic_data_passes_noise_model_and_physics`, `test_validation_detects_and_attributes_injected_anomalies`; E2E inspector validation + export | MET | KL-24 |
| 21 | Data inspection & quality | `Inspector.tsx`, `simulation/validation.py` (missing/invalid/stale/conflicting) | BE `test_vv_quality.py` (VV-009…012) | MET | KL-12 |
| 22 | Navigation research | `research/navigation.py` (A*, Dijkstra, QUBO formulation) | BE `test_navigation_classical_agree_and_revision`; E2E navigation | PARTIAL | KL-13 |
| 23 | Quantum-inspired optimisation | `research/qio.py` (simulated annealing, simulated bifurcation and tabu search vs greedy and exhaustive baselines, CI95) | BE `test_qio_comparison_comparable`, `test_qio_input_validation` (VV-015) | MET | KL-03 |
| 24 | AI/ML research & controlled improvement | `services/models_registry.py`, `research/health_model.py` | BE `test_vv_models.py` (VV-013/014) | MET | KL-23 |
| 25 | PRISM-SHIELD PQC lab | `services/crypto.py` (ML-DSA, ML-KEM, hybrid; 27-case suite) | BE `test_vv_crypto.py` (5); E2E VV-016/017 | PARTIAL | KL-04, KL-10, KL-32 |
| 26 | Experiment registry | `Experiments.tsx` (registry + compare), `services/experiments.py` | BE `test_lifecycle_transitions`; E2E operations | MET | |
| 27 | Recording & replay | `simulation/recorder.py`, `Replay.tsx` | BE `test_recording_evidence_and_replay`; E2E VV-019 | MET | KL-20 |
| 28 | Audit & evidence vault | `audit.py` hash chain, DB-enforced append-only, evidence packages signed | BE `test_vv_zz_audit.py`; E2E VV-018, VV-023 | MET | |
| 29 | Database & artifact storage | PostgreSQL 16, Alembic migration (41 tables), artifact store with SHA-256 | BE `test_backup_and_restore`; `DATABASE_DESIGN.md` | MET | |
| 30 | API & application services | 136 HTTP operations + 1 WS across 14 routers; OpenAPI at `/api/docs` | BE suite; `API_REFERENCE_GENERATED.md` | MET | |
| 31 | Technology stack | React/TS/Three.js, FastAPI, PostgreSQL, NumPy/SciPy, Parquet, Docker | `DEPENDENCY_INVENTORY.md` | MET | KL-22 |
| 32 | AWS hosted demonstration | `infrastructure/aws/` Terraform (EC2, ALB, SSM, restricted CIDR) | HCL parse only | NOT RUN | KL-05, KL-30, KL-32 |
| 33 | Responsive & multi-monitor | Breakpoints in `app.css`; detached windows | `measure_performance.mjs`: no overflow at 1600×1000 … 3840×2160 | MET | |
| 34 | Performance measured with hardware recorded | `reports/performance.json`; live display-rate indicator in cockpit | Performance measurement (tick p95 3.73 ms; API p95 < 12 ms) | MET | KL-34 |
| 35 | Software testing | 73 backend + 24 E2E tests; NOT RUN items listed | `TEST_REPORT.md` | MET | KL-33 |
| 36 | 23 engineering documents | `README.md` + `documentation/*.md` | File inventory | MET | |
| 37 | Project directory | Repository layout per `README.md` | Inspection | MET | |
| 38 | Demonstration experience | `DEMONSTRATION_GUIDE.md` (26 steps), demo provisioning CLI | E2E operations suite follows the same flow | MET | |
| 40 | Final quality review | Visual issues found and fixed (see TEST_REPORT §Defects); screenshots recaptured | Screenshots in `documentation/screenshots/` | MET | |
| 41 | Final export ZIP | `PRISM-LAB_V1.0_FULL_SOURCE.zip` | Release step | MET | |
| 32/offline | Offline deployment | `deployment/offline/` bundle + install (`--pull never`) | D-06; BE VV-021 | MET | KL-31 |

## FDD verification & validation cases

| VV | Title | Test(s) | Status |
|---|---|---|---|
| VV-001 | Authentication | BE `test_authorised_login_and_me`, `test_bad_password_generic_message_and_audited`, `test_unauthenticated_rejected`, `test_lockout_after_repeated_failures`, `test_session_lock_unlock`, `test_password_policy_and_admin_created_user`, `test_admin_reset_code_flow`; E2E access ×3 | PASS |
| VV-002 | Roles | BE `test_role_separation`, `test_denials_audited`; E2E access ×2 | PASS |
| VV-003 | Scenario creation | BE `test_scenario_creation_persists` | PASS |
| VV-004 | Scenario validation | BE `test_invalid_configuration_detected_not_repaired`, `test_demo_workspace_requires_approved_and_separation_of_duties` | PASS |
| VV-005 | Initialisation | BE `test_initialisation_loads_approved_configuration` | PASS |
| VV-006 | Dual console | BE `test_dual_console_same_run_identity_and_truth_isolation`, `test_ws_rejects_missing_or_bad_auth`; E2E dual-console, detached PFD | PASS |
| VV-007 | Pause / resume | BE `test_lifecycle_transitions`, `test_idempotency_key` | PASS |
| VV-008 | Recording | BE `test_recording_evidence_and_replay`, `test_storage_fault_reported_not_hidden` | PASS |
| VV-009 | Missing data | BE `test_missing_data_labelled_missing`, `test_missing_never_zero_filled`, `test_availability_bounded_and_counts_consistent`; E2E fault via UI | PASS |
| VV-010 | Invalid data | BE `test_invalid_records_rejected_and_quarantined` | PASS |
| VV-011 | Stale data | BE `test_stale_observation_status` | PASS |
| VV-012 | Conflicting evidence | BE `test_conflicting_evidence_explicit`, `test_signature_calibration_duplicate_faults`, `test_validation_detects_and_attributes_injected_anomalies` | PASS |
| VV-013 | Model evaluation | BE `test_evaluation_linked_to_exact_version_and_governed_activation` | PASS |
| VV-014 | Unapproved model | BE `test_unapproved_model_activation_blocked` | PASS |
| VV-015 | QIO | BE `test_qio_comparison_comparable`, `test_qio_input_validation`; E2E navigation/QIO | PASS |
| VV-016 | Valid signature | BE `test_sign_verify_roundtrip`, `test_crypto_suite_all_pass`, `test_kem_and_hybrid`; E2E evidence valid | PASS |
| VV-017 | Modified artifact | BE `test_modified_message_and_revoked_key_rejected`, `test_evidence_package_manifest_and_tamper_detection`; E2E tampered package | PASS |
| VV-018 | Audit | BE `test_audit_chain_intact_and_events_preserved`, `test_audit_append_only_enforced_by_database`, `test_audit_scrubs_secrets`, `test_own_audit_scope`; E2E audit chain | PASS |
| VV-019 | Replay | BE `test_recording_evidence_and_replay`; E2E replay | PASS |
| VV-020 | Backup | BE `test_backup_and_restore`; D-07 | PASS |
| VV-021 | Offline | BE `test_core_features_without_internet`; D-06 | PASS |
| VV-022 | Service interruption | BE `test_service_interruption_reported`, `test_crypto_service_interruption` | PASS |
| VV-023 | Evidence export | BE `test_evidence_package_manifest_and_tamper_detection`; E2E evidence export | PASS |
| VV-024 | Version | BE `test_version_identifiable` | PASS |
| VV-025 | UI accessibility | E2E a11y ×4 (keyboard, names + glyph, contrast, disabled reason) | PASS (automated; KL-33) |
