#!/usr/bin/env bash
# PRISM-LAB backup: PostgreSQL custom-format dump + storage directory archive + SHA-384 manifest.
# Usage: scripts/backup.sh [output_dir]
# Reads PRISM_DATABASE_URL (SQLAlchemy URL) and PRISM_STORAGE_DIR from the environment.
# The keystore directory is included ONLY in encrypted form (it is sealed with PRISM_KEYSTORE_KEY);
# PRISM_KEYSTORE_KEY itself is never written to the backup. Store it separately.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/var/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="$OUT/prism-backup-$STAMP"
DBURL="${PRISM_DATABASE_URL:-postgresql+psycopg://prism:prism_dev_only@localhost:5432/prism}"
LIBPQ="${DBURL/postgresql+psycopg:/postgresql:}"
STORAGE="${PRISM_STORAGE_DIR:-$ROOT/var/storage}"
command -v pg_dump >/dev/null || { echo "pg_dump not found (install postgresql-client 16)" >&2; exit 2; }
mkdir -p "$DEST"
chmod 700 "$DEST"
echo "[backup] database -> $DEST/database.dump"
pg_dump -Fc --no-owner -f "$DEST/database.dump" "$LIBPQ"
if [ -d "$STORAGE" ]; then
  echo "[backup] storage $STORAGE -> $DEST/storage.tar.gz"
  tar -C "$(dirname "$STORAGE")" -czf "$DEST/storage.tar.gz" "$(basename "$STORAGE")"
else
  echo "[backup] storage directory $STORAGE absent; skipped"
fi
cat > "$DEST/BACKUP_INFO.txt" <<INFO
created_utc=$STAMP
app_version=$(cd "$ROOT/backend" && python3 -c 'import app;print(app.APP_VERSION)' 2>/dev/null || echo unknown)
git_revision=$(git -C "$ROOT" rev-parse --short=12 HEAD 2>/dev/null || echo unknown)
note=Restore with scripts/restore.sh $DEST ; PRISM_KEYSTORE_KEY is NOT included and must be supplied separately.
INFO
(cd "$DEST" && sha384sum database.dump $( [ -f storage.tar.gz ] && echo storage.tar.gz ) BACKUP_INFO.txt > SHA384SUMS)
echo "[backup] complete: $DEST"
cat "$DEST/SHA384SUMS"
