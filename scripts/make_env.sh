#!/usr/bin/env bash
# Create .env from .env.example with freshly generated secrets. Refuses to overwrite an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -e .env ] && { echo ".env already exists; not overwriting" >&2; exit 1; }
umask 077
DBPW="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"
KSK="$(python3 -c 'import secrets,base64;print(base64.b64encode(secrets.token_bytes(32)).decode())')"
sed -e "s|^PRISM_DB_PASSWORD=.*|PRISM_DB_PASSWORD=$DBPW|" -e "s|^PRISM_KEYSTORE_KEY=.*|PRISM_KEYSTORE_KEY=$KSK|" .env.example > .env
echo "Wrote .env (mode 0600). Back up PRISM_KEYSTORE_KEY separately: without it, sealed keys cannot be opened."
