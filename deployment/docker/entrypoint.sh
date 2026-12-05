#!/bin/sh
# Container entrypoint. Commands: serve (default) | migrate | provision-demo-users | bootstrap-admin | preflight | verify-audit
set -e
cd /opt/prism/backend
case "${1:-serve}" in
  serve)
    python -m app.cli migrate
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="${PRISM_TRUSTED_PROXIES:-127.0.0.1}" ;;
  *)
    exec python -m app.cli "$@" ;;
esac
