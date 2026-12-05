# System Architecture

## Context

```mermaid
flowchart LR
  subgraph Browser["Browser windows (React 19 + Three.js)"]
    CC[Command Centre] --- CK[PRISM-COCKPIT / detached PFD, MFD, 3-D windows]
    CT[PRISM-CONTROL] --- RS[Research, Data, Evidence modules]
  end
  Browser -- "HTTPS JSON /api/* (Bearer session token)" --> API
  Browser -- "WebSocket /ws/experiments/{id} (auth as first message)" --> WS
  subgraph Server["Application process (FastAPI / Uvicorn)"]
    API[REST routers + RBAC] --> SVC[Services]
    WS[Telemetry hub] --> RT
    SVC --> RT[Experiment runtime threads]
    RT --> SIM[GRAM-1 model] & SRC[Synthetic sources] & VAL[Validation pipeline] & ADV[Advisory engine + independent checker]
    RT --> REC[Recorder]
    SVC --> CRY[PQC keystore + signing] & RES[Research: fusion / navigation / QIO / health models]
  end
  API --> PG[(PostgreSQL 16)]
  RT --> PG
  REC --> FS[(Storage dir: recordings, datasets, artifacts, reports, sealed keystore)]
  CRY --> FS
```

One Python process hosts the API, WebSocket hub and experiment runtimes; PostgreSQL holds
metadata, audit and registries; the storage directory holds bulk evidence. The built frontend is
served by the same process (`frontend/dist`), so a deployment needs one port.

## Telemetry data flow (one tick, 10 Hz)

```mermaid
sequenceDiagram
  participant M as GRAM-1 model (truth)
  participant S as Synthetic sources
  participant F as Fault injector
  participant V as Validation pipeline
  participant A as Advisory engine
  participant C as Independent checker
  participant R as Recorder
  participant H as WS hub
  M->>S: truth state (restricted)
  S->>F: observation records (value, time, seq, signature)
  F->>V: possibly altered records (missing, stale, corrupt, conflicting…)
  V->>V: schema, range, rate, time, signature, calibration, duplicate, consistency
  V->>A: accepted observations + per-source status
  A->>C: proposed advisory + evidence
  C-->>A: CONFIRMED / NOT_CONFIRMED / INSUFFICIENT_EVIDENCE
  A->>R: receipts, events
  V->>R: observations (accepted and rejected)
  H-->>Pilot: role-filtered frame (no truth, no fault labels, no configured environment)
  H-->>Controller: frame + controller block (truth, active faults)
```

The role filter is applied on the server when the frame is serialised for each connection; the
pilot role never receives the `controller` block or `environment.configured`.

## Experiment lifecycle

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> VALIDATED: validate
  VALIDATED --> INITIALISED: initialise
  INITIALISED --> RUNNING: start
  RUNNING --> PAUSED: pause
  PAUSED --> RUNNING: resume
  PAUSED --> PAUSED: step (1..600 ticks)
  INITIALISED --> STOPPING: stop
  RUNNING --> STOPPING: stop
  PAUSED --> STOPPING: stop
  STOPPING --> COMPLETED
  RUNNING --> FAILED: runtime error (reported, never hidden)
  COMPLETED --> ARCHIVED: archive
  FAILED --> ARCHIVED: archive
```

Commands accept an `Idempotency-Key` header; illegal transitions are rejected with `409 ILLEGAL_TRANSITION`.
`reset` and `record` are separate controller commands (record toggles recording before or during a run).

## Components

| Layer | Location | Responsibility |
|---|---|---|
| Frontend | `frontend/src` | 22 modules, multi-window views (`/window/:view`), live context shared across windows via BroadcastChannel |
| API | `backend/app/routers` | 14 router modules, 132 HTTP operations + 1 WebSocket ([API reference](API_REFERENCE_GENERATED.md)) |
| Security | `backend/app/security.py`, `deps.py`, `rbac.py` | Argon2id passwords, opaque session tokens (hash stored), idle/absolute expiry, lockout, RBAC |
| Simulation | `backend/app/simulation` | model, sources, faults, validation, advisories, runtime, recorder, terrain |
| Services | `backend/app/services` | crypto, datasets, reports, E-COP, catalogue, models registry, research jobs, observability, startup |
| Research | `backend/app/research` | fusion, navigation, QIO, health models |
| Persistence | PostgreSQL 16 + storage directory | 41 tables ([schema](DATABASE_SCHEMA_GENERATED.md)); JSONL/Parquet/NumPy/PNG files |
| Deployment | `deployment/`, `infrastructure/aws`, `docker-compose.yml` | container image, compose stack, offline bundle, AWS demo Terraform |

## Storage tiers

| Tier | Content | Format |
|---|---|---|
| 1 — database | users, sessions, experiments, events, receipts, observation metadata, registries, audit | PostgreSQL |
| 2 — working storage | frames, observations, events per experiment | JSON Lines + binary blobs (`recordings/`) |
| 3 — datasets | generated datasets | fixed binary, NumPy `.npy`, PNG, Parquet, CSV + manifest |
| 4 — evidence | evidence packages | ZIP with MANIFEST.json (SHA-384 per file) + ML-DSA-65 SIGNATURE.json |

## Concurrency and timing

Each running experiment has a runtime thread ticking at `PRISM_SIM_TICK_HZ` (default 10 Hz). The
hub fans frames to WebSocket subscribers. Tick time, overruns and p95 latency are measured and
shown in PRISM-VITAL and the cockpit status strip (display frame rate is measured in the browser).
Paused experiments can be single-stepped, which makes tests deterministic.

## Deployment profiles

| Profile | Description | Doc |
|---|---|---|
| local | uvicorn + local PostgreSQL | [ADMINISTRATOR_MANUAL](ADMINISTRATOR_MANUAL.md) |
| offline | docker compose from an air-gapped bundle, no outbound network | [OFFLINE_DEPLOYMENT](OFFLINE_DEPLOYMENT.md) |
| aws-demo | one private EC2 host behind an ALB restricted to operator CIDRs | [AWS_DEPLOYMENT](AWS_DEPLOYMENT.md) |
