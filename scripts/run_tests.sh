#!/usr/bin/env bash
# Run PRISM-LAB automated tests and write real execution reports to reports/.
#   scripts/run_tests.sh backend   # pytest VV suite against PRISM_TEST_DATABASE_URL (default: local prism_test DB)
#   scripts/run_tests.sh e2e       # Playwright suite against a RUNNING server (PRISM_E2E_BASE, default http://localhost:8000)
#   scripts/run_tests.sh all
# E2E needs demo accounts: python -m app.cli provision-demo-users --output var/e2e-users.json
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
what="${1:-all}"
if [ "$what" = backend ] || [ "$what" = all ]; then
  (cd "$ROOT/backend" && python -m pytest --junitxml="$ROOT/reports/backend-junit.xml")
fi
if [ "$what" = e2e ] || [ "$what" = all ]; then
  : "${PRISM_E2E_CREDS:=$ROOT/var/e2e-users.json}"
  [ -f "$PRISM_E2E_CREDS" ] || { echo "missing $PRISM_E2E_CREDS (provision demo users with --output)"; exit 2; }
  export PRISM_E2E_CREDS
  (cd "$ROOT/frontend" && npx playwright test --trace off)
fi
