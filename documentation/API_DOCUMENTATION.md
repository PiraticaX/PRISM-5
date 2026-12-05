# API Documentation

The complete operation list with the permission enforced by each endpoint is generated from the
code: **[API_REFERENCE_GENERATED.md](API_REFERENCE_GENERATED.md)** (132 HTTP operations + 1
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
| Experiments | `/api/experiments` | create, commands, snapshot, events, observations, faults, conditions, environment, traffic, bookmarks, receipts, recording/replay frames |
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
