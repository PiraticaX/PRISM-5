# Offline (Air-Gapped) Deployment

PRISM-LAB needs no internet access at runtime: fonts are bundled, no external AI or telemetry
service is called, and all research code runs in-process. VV-021 runs the core features with every
non-loopback connection blocked and asserts that no outbound connection was attempted.

## 1. Build the bundle on a connected build machine

Requirements: Docker Engine 24+ with buildx and the compose plugin, Python 3, git.

```bash
deployment/offline/build_offline_bundle.sh              # -> var/offline/prism-lab-offline-1.0.0.tar (+ .sha384)
```

Behind a TLS-intercepting proxy pass its CA as a build secret:
`PRISM_BUILD_FLAGS="--secret id=ca,src=/path/to/ca.crt" deployment/offline/build_offline_bundle.sh`.

The bundle contains: `images/prism-lab-1.0.0.tar.gz`, `images/postgres-16-bookworm.tar.gz`,
`docker-compose.yml`, `.env.example`, `scripts/make_env.sh`, `scripts/install_offline.sh`, the
documentation, and `SHA384SUMS` over every file.

## 2. Transfer

Move the `.tar` and `.tar.sha384` through your approved media process. On the isolated host:

```bash
sha384sum -c prism-lab-offline-1.0.0.tar.sha384
tar -xf prism-lab-offline-1.0.0.tar && cd prism-lab-offline-1.0.0
```

## 3. Install

The isolated host needs Docker Engine with the compose plugin installed from approved media.

```bash
scripts/install_offline.sh
```

The script verifies every checksum, loads the images, creates `.env` with fresh random secrets
(mode 0600) if absent, starts the stack with `docker compose up -d --no-build --pull never`, waits
for health and prints the preflight result. Then:

```bash
docker compose run --rm app bootstrap-admin --username admin
docker compose run --rm app provision-demo-users --days 14     # optional, for demonstrations
```

Open `http://localhost:8000` (set `PRISM_BIND=0.0.0.0` in `.env` to serve the laboratory network;
put a TLS reverse proxy in front for anything beyond a single host).

**Keep a copy of `PRISM_KEYSTORE_KEY` from `.env` in your key-custody process.** Without it the
sealed laboratory keys cannot be opened after a rebuild.

## 4. Verified in this release

On 2026-12-04 the install path was executed in the build environment: both images were removed from
the engine, loaded only from the bundle tarballs, and started with `--pull never`. All 11 preflight
checks passed (PF-06 keystore PERSISTENT). See TEST_REPORT §Deployment.

## 5. Operating offline

* Updates: build a new bundle, transfer, run `install_offline.sh` again (migrations run on start).
* Backups: `docker compose exec -T db pg_dump -U prism -Fc prism > prism.dump` plus a copy of the
  `storage` volume (see ADMINISTRATOR_MANUAL §Backup and restore).
* Time: keep the host clock synchronised to a local time source; audit and session expiry rely on it.

## Without containers

The local installation in ADMINISTRATOR_MANUAL also works offline once Python wheels
(`pip download -r backend/requirements.txt`) and the built `frontend/dist` are carried across.
