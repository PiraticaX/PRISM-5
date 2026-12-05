# Administrator Manual

## Requirements

| Item | Minimum | Recommended |
|---|---|---|
| CPU / RAM | 2 cores / 4 GB | 4 cores / 16 GB |
| Disk | 10 GB (startup check PF-05 requires ≥ 512 MB free for recording) | 100 GB |
| Software | Python 3.13, Node.js 22 (build only), PostgreSQL 16 client+server | Docker Engine 24+ with compose for container profiles |
| GPU | not used (PF-11 reports GPU as UNAVAILABLE / NOT_APPLICABLE) | — |

## Local installation

```bash
git clone <repository> prism-lab && cd prism-lab        # or unzip PRISM-LAB_V1.0_FULL_SOURCE.zip
sudo -u postgres psql -c "CREATE ROLE prism LOGIN PASSWORD '<local password>'" -c "CREATE DATABASE prism OWNER prism"
export PRISM_DATABASE_URL=postgresql+psycopg://prism:<local password>@localhost:5432/prism
export PRISM_KEYSTORE_KEY=<32 random bytes, base64>     # python3 -c 'import secrets,base64;print(base64.b64encode(secrets.token_bytes(32)).decode())'
cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m app.cli migrate          # schema upgrade, then reference data (roles, workspaces, scenarios, catalogue)
cd ../frontend && npm ci && npm run build && cd ../backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Docker alternative: `scripts/make_env.sh` (writes `.env` with random secrets, mode 0600) then
`docker compose up -d --build`; administrative commands run as
`docker compose run --rm app <command>`.

Every copy of the release folder uses the same compose project name (`prism-lab`), so all copies share
the Docker volumes `prism-lab_pgdata` and `prism-lab_storage`. PostgreSQL keeps the password it was first
initialised with, and sealed keys need the original `PRISM_KEYSTORE_KEY`. A second extracted copy with a
newly generated `.env` therefore fails with `password authentication failed for user "prism"`.
`scripts/make_env.sh` refuses to generate new secrets when `prism-lab_pgdata` already exists. In that case,
either copy the earlier install's `.env` into the new folder to keep the data, or run `docker compose down -v`
(this **permanently deletes** the database and recordings) and then `scripts/make_env.sh --new-database`.

### Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `PRISM_DATABASE_URL` | local dev URL | SQLAlchemy URL (`postgresql+psycopg://…`) |
| `PRISM_KEYSTORE_KEY` | unset → EPHEMERAL keystore | base64 32-byte key sealing private keys |
| `PRISM_STORAGE_DIR` | `var/storage` | recordings, datasets, artifacts, reports, keystore |
| `PRISM_DEPLOYMENT_PROFILE` | `offline` | `offline` or `aws-demo` (shown in Command Centre) |
| `PRISM_ENVIRONMENT` | `development` | label shown in the UI and recorded with experiments |
| `PRISM_SIM_TICK_HZ` | 10 | runtime tick rate |
| `PRISM_SESSION_IDLE_MINUTES` / `PRISM_SESSION_ABSOLUTE_HOURS` | 30 / 8 | session limits |
| `PRISM_LOGIN_MAX_FAILURES` / `PRISM_LOGIN_LOCKOUT_SECONDS` | 5 / 300 | lockout |
| `PRISM_MIN_FREE_DISK_MB` | 512 | PF-05 threshold |
| `PRISM_ALLOWED_ORIGINS` | localhost:5173 | CORS origins (only for a separate dev server) |
| `PRISM_FRONTEND_DIST` | `frontend/dist` | built UI served by the backend |
| `PRISM_BUILD_ID` | git revision | build identifier recorded with experiments |

## Startup checks

On start the server runs 11 preflight checks (also `python -m app.cli preflight`, and *Re-run preflight* in
Administration → Platform): PF-01 configuration, PF-02 database, PF-03 schema revision and
audit triggers, PF-04 audit chain, PF-05 storage, PF-06 keystore and signing key, PF-07 PQC self-test,
PF-08 simulation self-test, PF-09 advisory engine and model registry, PF-10 brand assets and
frontend bundle, PF-11 compute. A FAIL blocks sign-in on the startup screen; WARN is shown.

## Accounts and demonstration users

There are no built-in passwords.

```bash
python -m app.cli bootstrap-admin --username admin --output ../var/admin.json
python -m app.cli provision-demo-users --days 14 --output ../var/demo-users.json
```

* `bootstrap-admin` refuses to run if an active administrator exists (use `--force` deliberately).
  The password is random, written once (0600 file or the terminal) and must be changed at first sign-in.
* `provision-demo-users` creates or rotates `demo.pilot`, `demo.controller`, `demo.engineer`,
  `demo.reviewer`, `demo.visitor` with random passwords and an expiry; re-running rotates passwords.
  Distribute the file securely, then delete it.
* Further accounts: Administration → Users (create, change role/workspaces, disable, unlock, issue
  one-time reset code). Sessions can be listed and revoked; security events are listed there too.

## Loading synthetic datasets

See SYNTHETIC_DATA_SPECIFICATION §Generating and loading datasets
(`scripts/generate_datasets.py` for files; Data Lab or `POST /api/data/datasets` for registered datasets).

## Logs and monitoring

| Source | Where |
|---|---|
| Application and access log | stdout/stderr of uvicorn (`docker compose logs -f app`; systemd journal if run as a service) |
| Audit trail | Audit & Evidence Vault; `GET /api/audit/events`; export `GET /api/audit/export`; `python -m app.cli verify-audit` |
| Security events | Administration → Security |
| Health history | Command Centre / `GET /api/system/health-history` (stored in `system_health_records`) |
| Metrics | `GET /api/system/metrics` (Prometheus text format, `system.view` required) |
| Experiment events | PRISM-CONTROL event log; `GET /api/experiments/{id}/events` |

Logs never contain passwords, tokens or keys. Use the correlation id from an error message
(`X-Correlation-ID`) to find the matching log lines and audit events.

## Backup and restore

```bash
scripts/backup.sh /secure/backups          # pg_dump -Fc + storage.tar.gz + BACKUP_INFO.txt + SHA384SUMS
scripts/restore.sh /secure/backups/prism-backup-<UTC> # verify sums, confirm, pg_restore --clean, restore storage, verify audit chain
```

Stop the backend before restoring. `PRISM_KEYSTORE_KEY` is deliberately **not** in the backup:
store it in your key-custody process, otherwise restored sealed keys cannot be opened.
Container deployments: `docker compose exec -T db pg_dump -U prism -Fc prism > prism.dump`,
restore with `docker compose exec -T db pg_restore -U prism -d prism --clean < prism.dump`, and back
up the `storage` volume. VV-020 exercises dump → restore into a fresh database → audit chain intact.

## Updates and migrations

1. Back up (above).
2. Obtain the new release (git pull / new ZIP / new offline bundle).
3. `pip install -r backend/requirements.txt`, `npm ci && npm run build` (or rebuild the image).
4. `python -m app.cli migrate` (the container entrypoint runs it automatically).
5. Restart; check preflight (PF-03 confirms the schema revision) and the Validation Centre.
6. Re-run `scripts/run_tests.sh` in a test environment before demonstrations.

Experiments record the application version and build id, so results from different releases remain
distinguishable (VV-024).

## Housekeeping

* Archive finished experiments (Experiment Registry) to make them immutable.
* Storage use per category: Command Centre / `GET /api/system/storage-usage`.
* Demo accounts expire automatically; disable leftover accounts after demonstrations.
