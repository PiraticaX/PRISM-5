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
| 30 | API & application services | 158 HTTP operations + 1 WS across 15 routers; OpenAPI at `/api/docs` | BE suite; `API_REFERENCE_GENERATED.md` | MET | |
| 31 | Technology stack | React/TS/Three.js, FastAPI, PostgreSQL, NumPy/SciPy, Parquet, Docker | `DEPENDENCY_INVENTORY.md` | MET | KL-22 |
| 32 | AWS hosted demonstration | `infrastructure/aws/` Terraform (EC2, ALB, SSM, restricted CIDR) | HCL parse only | NOT RUN | KL-05, KL-30, KL-32 |
| 33 | Responsive & multi-monitor | Breakpoints in `app.css`; detached windows | `measure_performance.mjs`: no overflow at 1600×1000 … 3840×2160 | MET | |
| 34 | Performance measured with hardware recorded | `reports/performance.json`; live display-rate indicator in cockpit | Performance measurement (tick p95 3.73 ms; API p95 < 12 ms) | MET | KL-34 |
| 35 | Software testing | 73 backend + 24 E2E tests; NOT RUN items listed | `TEST_REPORT.md` | MET | KL-33 |
| 36 | 23 engineering documents | `README.md` + `documentation/*.md` | File inventory | MET | |
| 37 | Project directory | Repository layout per `README.md` | Inspection | MET | |
| 38 | Demonstration experience | `DEMONSTRATION_GUIDE.md` (26 steps), demo provisioning CLI | E2E operations suite follows the same flow | MET | |
| 40 | Final quality review | Visual issues found and fixed (see TEST_REPORT §Defects); screenshots recaptured | Screenshots in `documentation/screenshots/` | MET | |
| 41 | Final export ZIP | `PRISM-LAB_V1.1_FULL_SOURCE.zip` | Release step | MET | |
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

## Release 1.1 — terrain and resilience expansion

Generated from executed results (`reports/vv_results.json`, `reports/e2e-results.json`). A requirement is PASS only
when at least one executed test or recorded measurement for it passed.

| TR | Requirement | Implementation | Backend tests (executed) | E2E (executed) | Status |
|---|---|---|---|---|---|
| TR-01 | Deterministic fictional terrain worlds (Highland Basin, Coastal Plateau, Riverine Plain) regenerated identically from seed and revision | `world/terrain.py`, `routers/terrain.py` (revisions, reproducibility) | `test_terrain_regenerates_identically_from_spec[FT-HIGHLANDS-02]` PASS; `test_terrain_regenerates_identically_from_spec[FT-COASTAL-PLATEAU-01]` PASS; `test_terrain_regenerates_identically_from_spec[FT-RIVERINE-01]` PASS; `test_terrain_revision_registry_and_permissions` PASS | — | PASS |
| TR-02 | Terrain classes, slope and aspect, rivers, roads/bridges/tunnels, settlements, buildings, structures, forests | `world/terrain.py` biomes, objects, safe-clearance envelope | `test_biomes_have_their_landforms_and_ground_objects` PASS; `test_safe_clearance_envelope_covers_terrain_and_obstacles` PASS | — | PASS |
| TR-03 | Tile manifests with SHA-384 content hashes and measured asset sizes | `world/terrain.py` `tile`/`manifest` (SHA-384, measured sizes) | `test_tile_manifests_hash_and_size_accounting` PASS | — | PASS |
| TR-04 | Render quality L0/L1/L2, instancing, client FPS / render p95 / drops, persistent fictional-terrain label | `instruments/Environment3D.tsx` L0/L1/L2, instancing, measured fps/p95 | `test_lod_grids_and_tree_budgets` PASS | — | PASS |
| TR-05 | Deterministic weather: cells with seeded motion, clouds, fog/haze, local terrain variation, icing proxy, sun angle | `world/weather.py` | `test_weather_is_deterministic_bounded_and_terrain_coupled` PASS | — | PASS |
| TR-06 | Declared sensor impacts of weather | `world/weather.py` impacts; runtime `_weather_view` | `test_weather_view_labels_and_relay_outage` PASS; `test_weather_forecast_product_and_declared_impacts` PASS | — | PASS |
| TR-07 | Pilot sees observed environment; controller sees configured and generated reference | `routers/_common.filter_frame`; scenario validation | `test_scenario_validation_for_worlds_and_weather_and_unregistered_world` PASS | — | PASS |
| TR-08 | Ten new synthetic dataset families | `synthetic/families_v2.py`, `synthetic/fixtures.py` (10 families) | `test_new_families_registered` PASS | — | PASS |
| TR-09 | Dataset contract: manifest, hash, sizes, ordering, duplicates, reproducibility, separation of duties, export only when approved | `services/datasets.py` contract | `test_new_family_dataset_contract[TERRAIN-ELEVATION]` PASS; `test_new_family_dataset_contract[TERRAIN-OBJECTS]` PASS; `test_new_family_dataset_contract[ATMOS-WEATHER]` PASS; `test_new_family_dataset_contract[SIM-TRAFFIC-NEUTRAL]` PASS; `test_new_family_dataset_contract[SENSOR-RADAR-ABSTRACT]` PASS; `test_new_family_dataset_contract[SENSOR-EOIR-ABSTRACT]` PASS; `test_new_family_dataset_contract[SENSOR-GNSS-INS]` PASS; `test_new_family_dataset_contract[SENSOR-RF-ABSTRACT]` PASS; `test_new_family_dataset_contract[AIRCRAFT-HEALTH-EXTENDED]` PASS; `test_new_family_dataset_contract[DECISION-RECEIPTS]` PASS | — | PASS |
| TR-10 | Per-observation timing stamps from capture to client render | runtime stamps, `POST /timing`, `useStream.ts` | `test_pilot_frame_has_situation_products_but_no_truth` PASS | — | PASS |
| TR-11 | Latency budget view with p50/p95/p99, drops, out-of-order and clock-skew warnings; 40 ms is a budget, not a claim | `runtime.latency_summary`, `GET /latency`, Timing window | `test_latency_summary_is_measured_with_budget_label` PASS | — | PASS |
| TR-12 | Generic sensors: GNSS/INS, radio altimeter, abstract range-bearing, abstract visual contact, RF link quality, ground weather relay | `simulation/situation.py` (NavEstimator, terrain awareness, traffic sensing) | `test_navigation_estimate_is_consistent_with_its_declared_uncertainty` PASS; `test_gnss_bias_is_withheld_and_outage_coasts_on_ins` PASS; `test_radio_altimeter_not_applicable_above_range_and_cross_checked_low_level` PASS; `test_recorded_terrain_run_passes_noise_tests_and_ins_drift_bound` PASS | — | PASS |
| TR-13 | Live fusion with stated method, residual and contributions; FUSION WITHHELD when assumptions fail | runtime `_fusion` | `test_live_fusion_inverse_variance_and_withheld_on_conflict` PASS | — | PASS |
| TR-14 | Fusion workbench: time alignment, clock skew, correlation, covariance intersection, Kalman, conservative fallback | `research/fusion.py` 1.1.0 (CI, conservative fallback, time alignment, skew) | `test_fusion_time_alignment_and_conservative_fallback` PASS; `test_fusion_api_accepts_new_methods_and_skew` PASS | — | PASS |
| TR-15 | 12 detachable pilot research windows with a common status bar | `components/windows.tsx`, `App.WINDOW_VIEWS` (12 windows) | — | pilot opens every release-1.1 window with a live status bar and no controller data PASS | PASS |
| TR-16 | Pilot and visitor never receive reference truth (live, detached, API, replay), enforced by the server | `filter_frame`, replay filter | `test_recorded_terrain_run_replays_new_products_role_filtered` PASS; `test_pilot_frame_has_situation_products_but_no_truth` PASS | pilot opens every release-1.1 window with a live status bar and no controller data PASS | PASS |
| TR-17 | Scenario Safety Controller: catalogue, bounds, finite duration, preview, audit, clear, post-condition validation | `simulation/safety_controller.py`, `/safety-controller/*`, `pages/SafetyController.tsx` | `test_catalogue_is_finite_bounded_and_restricted` PASS; `test_preview_rejects_out_of_bounds_and_unknown` PASS; `test_apply_post_conditions_observed_clear_and_audit` PASS | controller previews, applies and clears a bounded safety condition with observed post-conditions PASS | PASS |
| TR-18 | Nine safety advisory categories with evidence class, assumptions, projection, human-reviewed options and receipt | `simulation/situation_advisories.py`, `advisories.py` 1.1.0, receipt `extensions`, option review | `test_situation_advisories_options_review_and_receipt_integrity` PASS | pilot reviews a safety option on a link-degraded advisory (no execute action exists) PASS | PASS |
| TR-19 | Extended aircraft health with trend projection, applicability and limitations | runtime `_health_trends`, Systems window | `test_health_trend_projection_labelled` PASS | — | PASS |
| TR-20 | Route-safety map and fictional navigation using terrain, weather and restricted-area constraints only | terrain awareness projection; `POST /terrain/worlds/{wid}/route-safety`; Navigation page | `test_terrain_awareness_projection_and_tile_unavailable` PASS; `test_route_safety_over_fictional_terrain` PASS | engineer checks route clearance over fictional terrain PASS | PASS |
| TR-21 | Neutral traffic view: observed tracks with uncertainty, no adversary semantics | `TrafficSensing`, Traffic window | `test_neutral_traffic_tracks_from_sensing_and_non_cooperative_fallback` PASS | — | PASS |
| TR-22 | Recording and replay of the new data, role-filtered | recording/replay of new frame keys, role-filtered | `test_recorded_terrain_run_replays_new_products_role_filtered` PASS | — | PASS |
| TR-23 | Audit of every new state-changing action | `audit.record` on every new state change | `test_apply_post_conditions_observed_clear_and_audit` PASS; `test_situation_advisories_options_review_and_receipt_integrity` PASS | — | PASS |
| TR-24 | Prohibited concepts absent from code, fixtures, labels, APIs and docs | `tests/test_tr_scope_guardrails.py` | `test_no_prohibited_operational_concepts` PASS; `test_scanner_flags_a_prohibited_line` PASS | — | PASS |
| TR-25 | Accessibility of the new windows (names, keyboard, status text plus glyph) | accessible names, status text + glyph in new windows | — | pilot opens every release-1.1 window with a live status bar and no controller data PASS | PASS |
| TR-26 | Performance and latency measured under a defined synthetic load | `frontend/scripts/measure_terrain_latency.mjs` → `reports/latency_release11.json` | — | Measured 2026-12-05 (`reports/latency_release11.json`): end-to-end p95 31.5 ms vs 40 ms budget, WITHIN; 4 clients | PASS (measured; KL-35) |
| TR-27 | Workbench extensions: QIO measured memory, model registry rollback, evidence-only validation centre | `research/qio.py` (tracemalloc peak memory), `services/models_registry.activate(rollback)`, `services/catalogue.py`, Validation Centre reads executed results only | `test_catalogue_release_1_1_entries` PASS; `test_qio_runs_report_measured_peak_memory` PASS; `test_evaluation_linked_to_exact_version_and_governed_activation` PASS | — | PASS |
| TR-28 | Idempotency keys on new state-changing calls | `Idempotency-Key` on safety-controller apply | `test_apply_post_conditions_observed_clear_and_audit` PASS | — | PASS |
| TR-29 | Container deployment re-verified | `deployment/docker/Dockerfile`, image `prism-lab:1.1.0` | — | Image build + run against fresh DB: migrations to 0003, preflight PASS, version 1.1.0, role checks, route safety | PASS (executed; KL-36) |
