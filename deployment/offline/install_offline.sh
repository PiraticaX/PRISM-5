#!/usr/bin/env bash
# Install PRISM-LAB on an isolated (no network) host from the offline bundle.
# Run from inside the extracted bundle directory:  scripts/install_offline.sh
# Requires: Docker Engine with the compose plugin, already installed from approved media.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "[install] verifying bundle checksums"
sha384sum -c --quiet SHA384SUMS
for img in images/*.tar.gz; do echo "[install] loading $img"; gunzip -c "$img" | docker load; done
[ -f .env ] || scripts/make_env.sh
docker compose up -d --no-build --pull never
echo "[install] waiting for health"
for i in $(seq 1 60); do
  if docker compose exec -T app python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/system/health',timeout=2)" 2>/dev/null; then break; fi
  sleep 2
done
docker compose exec -T app python -m app.cli preflight || true
echo "[install] create the first administrator with:"
echo "  docker compose run --rm app bootstrap-admin --username admin"
echo "Then open http://localhost:8000 (or the host's address if PRISM_BIND was changed)."
