# Security Architecture

Scope: a laboratory platform processing synthetic data. These controls protect the integrity of
research evidence and the separation between pilot and controller information. They are not a
claim of accreditation for classified or operational use.

## Trust boundaries

```mermaid
flowchart LR
  U[Browser] -- TLS (ALB in aws-demo; localhost or lab network otherwise) --> APP
  subgraph APP[Application process]
    AUTH[authN: Argon2id, opaque tokens] --> RBAC[authZ: permission per endpoint, workspace membership]
    RBAC --> FILTER[role filter on telemetry frames]
  end
  APP --> DB[(PostgreSQL: hashes only, append-only audit)]
  APP --> KS[(sealed keystore)]
```

## Identity and sessions

| Control | Implementation |
|---|---|
| Passwords | Argon2id (argon2-cffi); policy ≥ 12 characters with at least three of lower case, upper case, digit, symbol (no password-history check in this release) |
| Sign-in failures | one generic message (`LOGIN_FAILED`); per-account lockout after 5 failures for 300 s; per-IP rate limit 20 sign-ins / 60 s |
| Tokens | 256-bit random opaque bearer tokens kept in browser `sessionStorage`; the server stores only SHA-384 hashes |
| Expiry | idle 30 min, absolute 8 h; screen lock with password unlock (repeated unlock failures end the session) |
| Initial accounts | no default passwords: `bootstrap-admin` and `provision-demo-users` generate random one-time passwords, shown once or written to a 0600 file; the administrator must change it at first sign-in; demo accounts expire (default 14 days) and re-provisioning rotates passwords |
| Resets | user requests (identical response whether or not the user exists) → administrator approval → one-time code |

## Authorisation

* 6 roles, 43 permissions (`backend/app/rbac.py`); every endpoint declares its permission and the
  generated [API reference](API_REFERENCE_GENERATED.md) lists them.
* Workspaces (demonstration, test, research) restrict where actions apply — e.g. engineers may
  inject faults only in test workspaces (`fault.inject.test`).
* "Delete protected evidence" is granted to nobody.
* Denials return 403 and are audited (`authorization.denied`).
* **Truth isolation:** frames and APIs omit the `controller` block (truth, active faults) and the
  configured environment for roles without `truth.view`; fault results, invalid-observation detail
  and planned faults are permission-gated. Verified by VV-002/VV-006 tests and the E2E pilot test.
  The recording's `truth.jsonl` stream (reference value, σ, fault labels per observation) is served only
  through sensor-data export with `include_truth=true` and the validation report, both requiring
  `truth.view`; plain export needs `sensor.export`, which pilots and visitors do not hold
  (`backend/tests/test_sensor_data.py`).
* **Flight commands** (`flight.command`: pilot, controller, engineer, admin) are bounded server-side to
  1000–39000 ft, 150–420 kt and 0–359.9°, allowed only for live runs, and audited.
* Separation of duties: creators cannot approve their own model versions; independent reviewer
  approvals for datasets and scenarios.

## Data protection

| Asset | Protection |
|---|---|
| Audit trail | SHA-384 hash chain; DB triggers reject UPDATE/DELETE/TRUNCATE; verification via UI, API and CLI; secret-bearing keys scrubbed before writing |
| Evidence packages | per-file SHA-384 manifest + ML-DSA-65 signature; verification detects modified, missing and unlisted files |
| Decision receipts | SHA-384 record hash re-verified on read |
| Observations | node HMAC-SHA384 tags; invalid tags rejected (`SIGNATURE_INVALID`) |
| Private keys | AES-256-GCM sealed keystore; never returned or logged |
| Secrets | from environment only (`PRISM_DATABASE_URL`, `PRISM_KEYSTORE_KEY`); `.env` is git-ignored and excluded from the release ZIP; `.env.example` holds no values |

## Application hardening

Security headers on every response: `Content-Security-Policy` (self only), `X-Frame-Options:
SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control:
no-store` for API responses. CORS limited to `PRISM_ALLOWED_ORIGINS`. Request bodies validated by
Pydantic; file uploads size-limited (evidence verification ≤ 200 MB). The WebSocket token is sent
as the first message, not in the URL, so it does not appear in access logs. Markdown in the
documentation reader is rendered with raw HTML escaped.

## Logging

Uvicorn access logs record method, path and status; application logs record lifecycle and
error events. Neither contains passwords, tokens, keys or secrets (tokens never appear in URLs). The release check scanned container logs for
`password|token|BEGIN PRIVATE` and found no matches (TEST_REPORT).

## Container and cloud

The image runs as an unprivileged user (uid 10001) with no OS packages added; the compose file
publishes only the app port, bound to 127.0.0.1 by default; the database is on an internal network.
The AWS profile places the host in a private subnet without SSH (SSM Session Manager only), with
IMDSv2 required, encrypted EBS, an ALB restricted to operator CIDRs (0.0.0.0/0 refused), and
secrets read from SSM SecureString at boot (not stored in Terraform state). This is a
demonstration configuration, **not an approved defence deployment**.

## Known gaps

No MFA, no external identity provider, single-node runtime, TLS terminated outside the app in
local/offline profiles. See KNOWN_LIMITATIONS.
