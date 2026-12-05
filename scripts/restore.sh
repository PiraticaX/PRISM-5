#!/usr/bin/env bash
# PRISM-LAB restore: verify SHA-384 manifest, restore the database dump into the target database
# (dropping existing objects) and unpack the storage archive. Stop the backend first.
# Usage: scripts/restore.sh <backup_dir> [--yes]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:?usage: restore.sh <backup_dir> [--yes]}"
DBURL="${PRISM_DATABASE_URL:-postgresql+psycopg://prism:prism_dev_only@localhost:5432/prism}"
LIBPQ="${DBURL/postgresql+psycopg:/postgresql:}"
STORAGE="${PRISM_STORAGE_DIR:-$ROOT/var/storage}"
command -v pg_restore >/dev/null || { echo "pg_restore not found" >&2; exit 2; }
echo "[restore] verifying checksums"
(cd "$SRC" && sha384sum -c SHA384SUMS)
if [ "${2:-}" != "--yes" ]; then
  read -r -p "This REPLACES the database at ${LIBPQ##*@} and storage at $STORAGE. Type RESTORE to continue: " ans
  [ "$ans" = "RESTORE" ] || { echo "aborted"; exit 1; }
fi
echo "[restore] database"
pg_restore --clean --if-exists --no-owner -d "$LIBPQ" "$SRC/database.dump"
if [ -f "$SRC/storage.tar.gz" ]; then
  echo "[restore] storage -> $STORAGE"
  if [ -d "$STORAGE" ]; then mv "$STORAGE" "$STORAGE.pre-restore-$(date -u +%s)"; fi
  TMPX="$(mktemp -d)"
  tar -C "$TMPX" -xzf "$SRC/storage.tar.gz"
  mkdir -p "$(dirname "$STORAGE")"
  mv "$TMPX"/* "$STORAGE"   # archive holds one top-level directory; it becomes PRISM_STORAGE_DIR
  rmdir "$TMPX"
fi
echo "[restore] verifying audit chain"
(cd "$ROOT/backend" && python3 -m app.cli verify-audit) || { echo "[restore] AUDIT CHAIN VERIFICATION FAILED" >&2; exit 3; }
echo "[restore] complete. Start the backend; preflight re-runs on startup."
