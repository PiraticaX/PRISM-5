# Deployment and tooling checks — actual execution record

Environment: Linux 4-CPU / 16 GB build container, Docker Engine 29.9.3 (compose v5.7.1), PostgreSQL 16.
Image builds used `--network host` and the environment's proxy CA as a BuildKit secret (`--secret id=ca,…`).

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
