# Dependency Inventory

All runtime dependencies are pinned. No dependency calls an external service at runtime.

## Backend (Python 3.13) — `backend/requirements.txt`

| Package | Version | Licence | Use |
|---|---|---|---|
| fastapi | 0.165.1 | MIT | HTTP API, WebSocket, OpenAPI |
| starlette | 1.10.0 | BSD-3-Clause | ASGI toolkit (static files, middleware) |
| uvicorn[standard] | 0.54.0 | BSD-3-Clause | ASGI server |
| websockets | 17.4 | BSD-3-Clause | WebSocket protocol for uvicorn |
| SQLAlchemy | 2.1.9 | MIT | ORM |
| alembic | 1.20.1 | MIT | migrations |
| psycopg[binary] | 3.3.9 | LGPL-3.0 | PostgreSQL driver |
| pydantic | 2.13.5 | MIT | request/response validation |
| numpy | 2.5.3 | BSD-3-Clause | simulation, research, datasets |
| scipy | 1.18.1 | BSD-3-Clause | Student-t confidence intervals in QIO summaries |
| pyarrow | 26.0.1 | Apache-2.0 | Parquet datasets and training data |
| psutil | 7.2.2 | BSD-3-Clause | host compute/storage metrics |
| argon2-cffi | 25.1.0 | MIT | Argon2id password hashing |
| cryptography | 50.0.1 | Apache-2.0 / BSD-3-Clause | ML-DSA, ML-KEM, HKDF, AES-GCM (bundled OpenSSL) |
| python-multipart | 0.0.34 | Apache-2.0 | file uploads (evidence verification) |
| pillow | 13.0.0 | MIT-CMU | PNG calibration images (LAB-IMG) |

Test only (`requirements-dev.txt`): pytest 9.1.1 (MIT), httpx 0.29.0 (BSD-3-Clause).
Documentation tooling (optional, not in requirements): none required; `scripts/gen_reference_docs.py`
uses the backend packages.

## Frontend (Node.js 22) — `frontend/package.json` / `package-lock.json`

| Package | Version | Licence | Use |
|---|---|---|---|
| react / react-dom | 19.3.1 | MIT | UI |
| react-router-dom | 7.18.7 | MIT | routing, multi-window routes |
| three | 0.187.0 | MIT | 3-D environment view |
| marked | 18.4.0 | MIT | in-app documentation rendering (raw HTML escaped) |
| @fontsource/ibm-plex-sans | 5.3.0 | OFL-1.1 | body font (bundled) |
| @fontsource/ibm-plex-mono | 5.3.0 | OFL-1.1 | data font (bundled) |
| @fontsource/barlow-semi-condensed | 5.3.0 | OFL-1.1 | DIN substitute (bundled) |
| vite | 8.4.1 | MIT | build (dev) |
| @vitejs/plugin-react | 6.3.1 | MIT | build (dev) |
| typescript | 7.0.2 | Apache-2.0 | type checking (dev) |
| @types/react, @types/react-dom, @types/three | 19.3.3 / 19.3.0 / 0.187.0 | MIT | types (dev) |
| @playwright/test | 1.63.0 | Apache-2.0 | E2E tests (dev) |

## Platform

| Component | Version | Licence |
|---|---|---|
| PostgreSQL | 16 | PostgreSQL Licence |
| Container base images | `python:3.13-slim-bookworm`, `node:22-bookworm-slim`, `postgres:16-bookworm` | various OSS |
| Terraform AWS provider | ~> 5.70 (aws-demo profile only) | MPL-2.0 |

## Assets

| Asset | Source | Licence / status |
|---|---|---|
| QIRIS logo files (`assets/brand/`) | supplied by the product owner | used unaltered; integrity in `SHA256SUMS` |

The release ZIP contains no `node_modules`, virtual environments, caches or build outputs; run
`npm ci` and `pip install -r backend/requirements.txt` to obtain the dependencies above.
