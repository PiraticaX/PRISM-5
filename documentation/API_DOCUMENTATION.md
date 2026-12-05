# API Documentation

The complete operation list with the permission enforced by each endpoint is generated from the
code: **[API_REFERENCE_GENERATED.md](API_REFERENCE_GENERATED.md)** (158 HTTP operations + 1
WebSocket; regenerate with `python scripts/gen_reference_docs.py`). A running server also serves
the OpenAPI schema at `/api/openapi.json` and an interactive explorer at `/api/docs`.

## Conventions

| Aspect | Rule |
|---|---|
| Base path | `/api` (JSON); WebSocket `/ws/experiments/{experiment_id}` |
| Authentication | `POST /api/auth/login {username, password}` → `{token, expires_at, user}`. Send `Authorization: Bearer <token>`. Tokens are opaque random values; only their SHA-384 hash is stored. |
| Session limits | idle timeout 30 min, absolute 8 h (configurable); `POST /api/auth/lock` / `unlock` for screen lock; `logout` revokes |
| Authorisation | Every endpoint declares its permission(s); a denial returns 403 `FORBIDDEN` and writes an `authorization.denied` audit event |
| Errors | `{"error": {"code", "message", "details", "correlation_id"}}`; the `X-Correlation-ID` response header matches |
| Idempotency | Mutating experiment commands accept `Idempotency-Key`; a replay returns the stored response |
| Time | ISO-8601 UTC; simulation time `sim_time_s` in seconds |
| Units | SI or aviation units declared per field (`unit`), never implied |
| Missing data | `null` value + `validity: "MISSING"` / `data_type: "UNAVAILABLE"`; never zero-filled |

Representative error codes: 401 `LOGIN_FAILED` (one generic sign-in failure message),
`UNAUTHENTICATED`, `SESSION_EXPIRED`, `SESSION_IDLE_TIMEOUT`, `SESSION_INVALID`, `SESSION_REVOKED`;
423 `ACCOUNT_LOCKED`, `SESSION_LOCKED`; 403 `FORBIDDEN`, `NOT_A_MEMBER`, `SEPARATION_OF_DUTIES`;
404 `NOT_FOUND`; 409 `ILLEGAL_TRANSITION`, `NOT_APPROVED`, `EXPERIMENT_NOT_FINISHED`;
410 `ARTIFACT_MISSING`; 422 `VALIDATION_FAILED`, `INVALID_ARGUMENT`, `PASSWORD_POLICY`;
429 `RATE_LIMITED`; 503 `SERVICE_UNAVAILABLE` (a laboratory service is interrupted by a fault test), `NOT_READY`.

## Main resource groups

| Group | Prefix | Purpose |
|---|---|---|
| Auth | `/api/auth` | login, logout, me, lock/unlock, password change, reset request/redeem, workspace selection |
| System | `/api/system` | health (public), ready, version, startup preflight, status, health history, metrics, deployments, storage calculator/usage |
| Admin | `/api/admin` | users, sessions, reset approvals, security events, roles & permissions, platform config |
| Scenarios | `/api/scenarios`, `/api/scenario-versions` | create, validate, approve, revise (versioned JSON configuration) |
| Experiments | `/api/experiments` | create, commands, snapshot, events, observations, faults, conditions, environment, traffic, flight commands, bookmarks, receipts, recording/replay frames, sensor-data export and validation |
| Fault cases / terrain | `/api/fault-cases`, `/api/terrain` | laboratory fault catalogue; terrain heightmaps |
| E-COP, receipts | `/api/ecop`, `/api/receipts` | questions, history; receipt detail, integrity, review |
| Data | `/api/data` | sources, catalogue, datasets (generate, validate, stats, manifest, review, export) |
| Research | `/api/research` | fusion runs and textbook check, navigation graphs and runs, QIO problems/runs/comparisons |
| Models | `/api/models` | registry, versions, training datasets, training, evaluation, approval, activation |
| Crypto | `/api/crypto` | algorithms, keys, sign, verify, KEM, hybrid envelope, test suite, signature records |
| Audit | `/api/audit` | events (role-scoped), chain verification, export |
| Reports | `/api/reports` | evidence package generate, list, download, verify |
| Validation | `/api/validation` | VV matrix and suite results read from `reports/` |
| Library | `/api/library` | documentation index and documents for the in-app reader |

## Flight commands and recorded sensor data

| Operation | Permission | Notes |
|---|---|---|
| `POST /api/experiments/{id}/flight-command` `{altitude_ft?, ias_kt?, heading_deg?}` | `flight.command` (pilot, controller, engineer, admin) | Selects autopilot targets for a live run (INITIALISED / RUNNING / PAUSED). Envelope: 1000–39000 ft, 150–420 kt IAS, heading 0–359.9°; at least one field. Omitted fields keep the current target. Audited (`flight.command`); emits a `FLIGHT_COMMAND` event. Response and every frame carry `autopilot` `{mode: COMMAND \| FLIGHT_PLAN, altitude_ft, ias_kt, heading_deg, data_type: COMMANDED}`. |
| `POST /api/experiments/{id}/flight-command/clear` | `flight.command` | Returns to the scenario flight plan (`FLIGHT_PLAN_RESUMED`). |
| `GET /api/experiments/{id}/sensor-data/export?format=csv\|parquet&include_truth=&sources=A,B&t_from=&t_to=` | `sensor.export` (controller, engineer, reviewer, admin); `include_truth=true` also needs `truth.view` | Every recorded observation with its validation outcome: `measurement_time_s, received_at_s, source_id, source_type, sequence_number, value, unit, validity, accepted, quality_flags, rejection_reasons, observation_id, data_type`. With truth: `truth_value, error, declared_sigma, fault_labels, sensor_anomaly`. Header `X-PRISM-Data-Notice`; Parquet schema metadata carries the notice, experiment, scenario version, config hash and seed. Live runs are flushed first. Audited (`sensor_data.exported`). |
| `POST /api/experiments/{id}/sensor-data/validate` | `truth.view` | Statistical and physical validation report (see SYNTHETIC_DATA_SPECIFICATION §Validation of recorded run data). Audited (`sensor_data.validated`). |

## WebSocket protocol

1. Connect to `/ws/experiments/{id}`.
2. Send `{"type": "auth", "token": "<session token>"}` within 5 s (the token is never put in the URL).
3. Receive `{"type": "frame", …}` at the runtime rate and `{"type": "event", …}` messages.
   Frames for roles without `truth.view` omit `controller` and `environment.configured`.
4. The server closes with code 4401 (authentication) or 4403 (permission) on failure.

Frame fields: `experiment_id, seq, state, sim_time_s, duration_s, model, instruments{IAS, ALT, VS,
PITCH, ROLL, HDG, MACH}` (each with `value, unit, validity, data_type, sources, flags, sigma`),
`subsystems` (41 channels), `fuel` (tanks, flows, `endurance` ESTIMATED, `at_scenario_end`
PREDICTED, balance check), `sources[]`, `quality`, `environment.observed`, `position`, `traffic`,
`advisories`, `events`, `perf`, `recording`, `services`, `health_model`, `bookmarks`, and
`controller{faults, truth}` for truth-view roles only.

## Example: run an experiment with curl

```bash
TOKEN=$(curl -s localhost:8000/api/auth/login -H 'content-type: application/json' \
  -d '{"username":"demo.controller","password":"<from provisioning file>"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
H="Authorization: Bearer $TOKEN"
EID=$(curl -s localhost:8000/api/experiments -H "$H" -H 'content-type: application/json' \
  -d '{"scenario_version_id":"SCN-DEMO-01-R1","title":"api example"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
for c in validate initialise start; do curl -s -X POST localhost:8000/api/experiments/$EID/commands/$c -H "$H" >/dev/null; done
curl -s localhost:8000/api/experiments/$EID/snapshot -H "$H" | python3 -m json.tool | head -40
curl -s -X POST localhost:8000/api/experiments/$EID/faults -H "$H" -H 'content-type: application/json' \
  -d '{"case_id":"FT-AVAIL-01","target":"ADC-2.IAS","intensity_pct":100,"duration_s":10}'
curl -s -X POST localhost:8000/api/experiments/$EID/commands/stop -H "$H"
```

## Release 1.1 endpoints (terrain and resilience expansion)

All of these are listed with their enforced permission in `API_REFERENCE_GENERATED.md`. State-changing calls are
audited and accept `Idempotency-Key`.

| Method and path | Permission | Purpose |
|---|---|---|
| `GET /api/terrain/biomes`, `GET /api/terrain/worlds`, `GET /api/terrain/worlds/{wid}` | `cockpit.view` or `scenario.view` | Fictional procedural worlds, their revisions and manifests |
| `POST /api/terrain/worlds` (`terrain.edit`), `POST /api/terrain/worlds/{wid}/reproducibility` (`validation.run`) | as stated | Register a world revision; regenerate and compare hashes |
| `GET /api/terrain/worlds/{wid}/elevation\|classes\|trees\|layers?lod=L0\|L1\|L2` | `cockpit.view` or `scenario.view` | Render data at a stated quality level |
| `GET /api/terrain/worlds/{wid}/tiles/{tid}[/{layer}]`, `GET .../profile` | `cockpit.view` or `scenario.view` | Tile manifests (SHA-384, measured sizes) and elevation profiles |
| `POST /api/terrain/worlds/{wid}/route-safety` | `cockpit.view` or `scenario.view` | Per-leg conservative clearance, fictional restricted / high-terrain areas crossed; CLEAR / REVIEW / CAUTION with limitations. Body: `waypoints` (2–20 of `{x_m, y_m}`), `altitude_m` (100–12000), `position_sigma_m`, `sim_time_s` |
| `GET /api/system/time` | none (public; returns only the server clock) | Server wall clock, used by clients to estimate their clock offset |
| `POST /api/experiments/{eid}/timing` | `cockpit.view` or `experiment.view` | Client timing report (transport, render, end-to-end, offset, RTT); negative values are discarded with a skew warning |
| `GET /api/experiments/{eid}/latency` | `cockpit.view` or `experiment.view` | Measured per-stage p50/p95/p99 against the 40 ms laboratory budget (a budget, not a claim) |
| `GET /api/experiments/safety-controller/catalogue` | `truth.view` | The 10 bounded condition kinds with parameter bounds, windows affected and post-conditions |
| `GET /api/experiments/{eid}/safety-controller` | `truth.view` | Active conditions with post-condition status, and history |
| `POST /api/experiments/{eid}/safety-controller/preview` | `truth.view` | Validate `{kind, params}` without applying; never repairs input |
| `POST /api/experiments/{eid}/safety-controller/apply` | `truth.view` and `fault.inject` (or `fault.inject.test` in a test workspace) | Apply a condition while RUNNING or PAUSED; 422 `VALIDATION_FAILED` when out of bounds (audited `safety_condition.rejected`) |
| `POST /api/experiments/{eid}/safety-controller/clear` | `truth.view` | Clear one (`condition_id`) or all active conditions |
| `POST /api/experiments/{eid}/advisories/{rid}/options/{oid}/review` | `advisory.acknowledge` | Record `CONSIDERED`, `NOT_APPLICABLE` or `DEFERRED` with an optional note. There is no execute decision |

Frame additions (role-filtered by the server): `navigation`, `terrain_awareness`, `traffic`, `weather`, `notices`,
`health_trends`, `timing`; advisories carry `extensions` (evidence class, assumptions, projection, safety options,
category label) and `option_reviews`. Pilot and visitor frames never contain `controller` (reference truth, weather
reference, navigation error, safety-controller conditions).
