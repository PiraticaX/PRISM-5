# PRISM-LAB

**QIRIS PRISM-LAB — Electronic Co-Pilot | Simulation, Engineering & Assurance Platform** · version 1.0.0

PRISM-LAB is a laboratory platform for researching how an *electronic co-pilot* should present
validated, uncertain and missing information to a human. It runs a fictional generic aircraft
model (**GRAM-1**), synthetic sensor sources, a data-validation pipeline, a deterministic advisory
engine with decision receipts, and research workbenches (measurement fusion, civilian graph
navigation, quantum-inspired optimisation benchmarks, ML model governance, post-quantum signatures).
A separate controller console injects laboratory faults and sees hidden reference truth that the
pilot console never receives.
During a run you can fly the aircraft with autopilot commands, inject anomalies, then download the
recorded sensor data (CSV / Parquet) and validate it statistically and physically
(`documentation/SYNTHETIC_DATA_SPECIFICATION.md` §Validation of recorded run data).

**Release archive:** `python3 scripts/build_release_zip.py` writes `release/PRISM-LAB_V1.0_FULL_SOURCE.zip` and its SHA-256 (the ZIP itself is not committed to git). It contains the complete source tree, migrations, scripts, documentation, screenshots and executed test reports. It is built from the repository's tracked files only, so it never contains `node_modules`, build output, runtime data, credential files or `.env` files.

> **What PRISM-LAB is not.** It is not an aircraft system, not certified, not approved by any
> defence or aviation authority (including DRDO), and makes no claim of operational readiness,
> tactical effectiveness or quantum advantage. All data is synthetic. See
> [KNOWN_LIMITATIONS](documentation/KNOWN_LIMITATIONS.md).

## Quick start (local, about 10 minutes)

Prerequisites: Python 3.13, Node.js 22, PostgreSQL 16 (`pg_dump`/`pg_restore` on PATH for backups).

```bash
# 1. database (once)
sudo -u postgres psql -c "CREATE ROLE prism LOGIN PASSWORD 'choose-a-local-password'" -c "CREATE DATABASE prism OWNER prism"
export PRISM_DATABASE_URL=postgresql+psycopg://prism:choose-a-local-password@localhost:5432/prism
export PRISM_KEYSTORE_KEY=$(python3 -c 'import secrets,base64;print(base64.b64encode(secrets.token_bytes(32)).decode())')   # keep it safe

# 2. backend
cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m app.cli migrate && mkdir -p ../var                                      # schema + reference data (roles, scenarios)
python -m app.cli bootstrap-admin --username admin --output ../var/admin.json      # one-time password, mode 0600
python -m app.cli provision-demo-users --days 14 --output ../var/demo-users.json  # five demo roles

# 3. frontend
cd ../frontend && npm ci && npm run build

# 4. run (serves the UI and API on one port)
cd ../backend && uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://localhost:8000>. The startup screen runs 11 real preflight checks; then sign in with an
account from step 2. With Docker instead: `scripts/make_env.sh && docker compose up -d --build`.
If an earlier copy was already installed with Docker, reuse its `.env` (see the Administrator Manual, "Local installation").

## Instruction index

| Task | Where |
|---|---|
| Local run | above; details in [ADMINISTRATOR_MANUAL §Local installation](documentation/ADMINISTRATOR_MANUAL.md#local-installation) |
| Offline (air-gapped) deployment | [OFFLINE_DEPLOYMENT](documentation/OFFLINE_DEPLOYMENT.md) |
| AWS demonstration configuration | [AWS_DEPLOYMENT](documentation/AWS_DEPLOYMENT.md) |
| Creating demo accounts | [ADMINISTRATOR_MANUAL §Accounts](documentation/ADMINISTRATOR_MANUAL.md#accounts-and-demonstration-users) |
| Loading synthetic datasets | [SYNTHETIC_DATA_SPECIFICATION §Generating](documentation/SYNTHETIC_DATA_SPECIFICATION.md#generating-and-loading-datasets) |
| Starting an experiment | [USER_MANUAL §Running an experiment](documentation/USER_MANUAL.md#running-an-experiment) |
| Running the demonstration | [DEMONSTRATION_GUIDE](documentation/DEMONSTRATION_GUIDE.md) |
| Logs | [ADMINISTRATOR_MANUAL §Logs](documentation/ADMINISTRATOR_MANUAL.md#logs-and-monitoring) |
| Backup / restore | [ADMINISTRATOR_MANUAL §Backup and restore](documentation/ADMINISTRATOR_MANUAL.md#backup-and-restore) |
| Updates | [ADMINISTRATOR_MANUAL §Updates](documentation/ADMINISTRATOR_MANUAL.md#updates-and-migrations) |
| Tests and their actual results | [TEST_REPORT](documentation/TEST_REPORT.md) |

## Repository layout

```
backend/            FastAPI application (app/), Alembic migrations, pytest VV suite
  app/simulation/   GRAM-1 model, synthetic sources, validation pipeline, advisories, runtime, recorder
  app/research/     fusion, navigation, QIO, health-model research code
  app/services/     crypto (ML-DSA/ML-KEM), datasets, reports, E-COP, catalogue, startup checks …
frontend/           React 19 + TypeScript + Three.js single-page app; e2e/ Playwright suite
assets/brand/       original QIRIS logo files (unaltered) + SHA256SUMS
synthetic-data/     output location for scripts/generate_datasets.py (generated, not committed)
research/           research notes index (code lives in backend/app/research)
cryptographic-lab/  PQC laboratory notes index (code lives in backend/app/services/crypto.py)
database/           schema notes (migrations live in backend/migrations)
deployment/         docker/ (image + entrypoint), offline/ (air-gapped bundle scripts)
infrastructure/aws/ Terraform for the AWS demonstration profile
scripts/            dataset generation, backup/restore, env creation, doc generation, test runner
documentation/      the 23 product documents + generated API/DB references + screenshots
reports/            actual test execution outputs (JUnit XML, VV results, E2E results)
tests/              index of the test suites (backend/tests, frontend/e2e)
```

Justified deviations from the suggested structure: Python research and cryptographic code lives in
the backend package so the API, tests and tools import one implementation; the top-level
`research/`, `cryptographic-lab/`, `database/` and `tests/` directories hold index READMEs pointing
there instead of duplicate copies.

## Licence and data

Source is provided for laboratory evaluation. All datasets are synthetic and generated by the
scripts in this repository; no classified, restricted, operational or real-aircraft data is used.
The QIRIS logo files in `assets/brand/` are used exactly as supplied.
