#!/usr/bin/env bash
# Build an air-gapped installation bundle on a CONNECTED build machine.
# Output: prism-lab-offline-<version>.tar containing container images, compose file, scripts, docs and SHA-384 sums.
# Usage: deployment/offline/build_offline_bundle.sh [output_dir]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${1:-$ROOT/var/offline}"
VER="$(cd "$ROOT/backend" && python3 -c 'import app;print(app.APP_VERSION)')"
STAGE="$(mktemp -d)/prism-lab-offline-$VER"
mkdir -p "$STAGE/images" "$OUT"
echo "[bundle] building application image"
docker build -f "$ROOT/deployment/docker/Dockerfile" -t "prism-lab:$VER" \
  --build-arg PRISM_BUILD_ID="git-$(git -C "$ROOT" rev-parse --short=12 HEAD 2>/dev/null || echo unknown)" ${PRISM_BUILD_FLAGS:-} "$ROOT"
docker pull postgres:16-bookworm
echo "[bundle] exporting images"
docker save "prism-lab:$VER" | gzip > "$STAGE/images/prism-lab-$VER.tar.gz"
docker save postgres:16-bookworm | gzip > "$STAGE/images/postgres-16-bookworm.tar.gz"
cp "$ROOT/docker-compose.yml" "$ROOT/.env.example" "$STAGE/"
sed -i 's#^\(    build:\)#    \# build section unused offline; image is loaded from images/\n\1#' "$STAGE/docker-compose.yml"
mkdir -p "$STAGE/scripts" "$STAGE/documentation"
cp "$ROOT/scripts/make_env.sh" "$ROOT/deployment/offline/install_offline.sh" "$STAGE/scripts/"
cp "$ROOT"/documentation/*.md "$STAGE/documentation/"
(cd "$STAGE" && find . -type f ! -name SHA384SUMS -print0 | sort -z | xargs -0 sha384sum > SHA384SUMS)
tar -C "$(dirname "$STAGE")" -cf "$OUT/prism-lab-offline-$VER.tar" "$(basename "$STAGE")"
rm -rf "$(dirname "$STAGE")"
sha384sum "$OUT/prism-lab-offline-$VER.tar" | tee "$OUT/prism-lab-offline-$VER.tar.sha384"
echo "[bundle] transfer both files to the isolated host via approved media and run scripts/install_offline.sh there"
