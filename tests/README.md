# tests/

| Suite | Location | Run | Output |
|---|---|---|---|
| Backend verification & validation (VV-001 … VV-024, 68 tests) | `backend/tests/` | `scripts/run_tests.sh backend` | `reports/backend-junit.xml`, `reports/vv_results.json` |
| Frontend end-to-end (Playwright, incl. VV-025 accessibility) | `frontend/e2e/` | `scripts/run_tests.sh e2e` | `reports/e2e-junit.xml`, `reports/e2e-results.json` |
| Deployment checks (container, compose, offline bundle, backup/restore) | `scripts/` + `deployment/` | see documentation/TEST_REPORT.md | `reports/deployment-tests.md` |

Results actually obtained for this release are in documentation/TEST_REPORT.md.
