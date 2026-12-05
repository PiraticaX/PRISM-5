#!/usr/bin/env bash
# Create .env from .env.example with freshly generated secrets. Refuses to overwrite an existing .env.
#
# The compose project is always named "prism-lab", so every copy of this folder shares the Docker
# volumes prism-lab_pgdata (database) and prism-lab_storage (recordings, sealed keys). PostgreSQL keeps
# the password it was first initialised with, and sealed keys need the original keystore key. New
# secrets would therefore lock this copy out of the existing data, so this script refuses when those
# volumes exist, unless --new-database is given.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -e .env ] && { echo ".env already exists; not overwriting" >&2; exit 1; }
if [ "${1:-}" != "--new-database" ] && command -v docker >/dev/null 2>&1 \
   && docker volume inspect prism-lab_pgdata >/dev/null 2>&1; then
  cat >&2 <<'MSG'
An existing PRISM-LAB database volume (prism-lab_pgdata) was found, created with the secrets in the
.env of an earlier install. New secrets would not match it ("password authentication failed").

  Keep the existing data:  copy the earlier install's .env into this folder, e.g.
                             cp /path/to/earlier/PRISM-LAB_V1.0/.env .env
  Start from scratch:      docker compose down -v      (PERMANENTLY deletes the old database and recordings)
                             scripts/make_env.sh --new-database
MSG
  exit 1
fi
umask 077
DBPW="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"
KSK="$(python3 -c 'import secrets,base64;print(base64.b64encode(secrets.token_bytes(32)).decode())')"
sed -e "s|^PRISM_DB_PASSWORD=.*|PRISM_DB_PASSWORD=$DBPW|" -e "s|^PRISM_KEYSTORE_KEY=.*|PRISM_KEYSTORE_KEY=$KSK|" .env.example > .env
echo "Wrote .env (mode 0600). Back up PRISM_KEYSTORE_KEY separately: without it, sealed keys cannot be opened."
