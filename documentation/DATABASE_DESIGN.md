# Database Design

PostgreSQL 16, accessed through SQLAlchemy 2.1 (psycopg 3). The schema is created and upgraded
only by Alembic (`python -m app.cli migrate`; migration `0001_initial`). The full column-level
reference is generated from the models: **[DATABASE_SCHEMA_GENERATED.md](DATABASE_SCHEMA_GENERATED.md)**
(41 tables).

## Entity groups

```mermaid
erDiagram
  users ||--o{ auth_sessions : has
  users ||--o{ workspace_members : belongs
  workspaces ||--o{ workspace_members : contains
  roles ||--o{ role_permissions : grants
  permissions ||--o{ role_permissions : granted
  scenarios ||--o{ scenario_versions : revisions
  scenario_versions ||--o{ experiments : configures
  experiments ||--o{ experiment_events : logs
  experiments ||--o{ observation_metadata : ingests
  experiments ||--o{ decision_receipts : issues
  experiments ||--o{ fault_test_results : tests
  experiments ||--o{ bookmarks : marks
  experiments ||--o{ report_registry : packaged
  fault_test_cases ||--o{ fault_test_results : defines
  datasets ||--o{ data_artifacts : files
  model_registry ||--o{ model_versions : versions
  model_versions ||--o{ model_evaluations : evaluated
  training_datasets ||--o{ model_versions : trains
  cryptographic_keys ||--o{ signature_records : signs
  benchmark_definitions ||--o{ benchmark_runs : runs
  benchmark_runs ||--o{ benchmark_metrics : measures
```

| Group | Tables |
|---|---|
| Identity & access | users, roles, permissions, role_permissions, workspaces, workspace_members, auth_sessions, password_reset_requests, security_events |
| Scenarios & experiments | scenarios, scenario_versions, experiments, experiment_events, bookmarks, idempotency_records |
| Observations & quality | data_sources, observation_metadata, fault_test_cases, fault_test_results |
| Advisories & assistant | decision_receipts, ecop_interactions |
| Data | datasets, data_artifacts |
| Research | fusion_evaluations, navigation_graphs, benchmark_definitions, benchmark_runs, benchmark_metrics |
| Models | model_registry, model_versions, training_datasets, model_evaluations, approval_records |
| Cryptography | cryptographic_keys (public material + keystore reference only), signature_records, crypto_test_runs |
| Evidence & operations | audit_events, report_registry, validation_results, system_health_records, deployment_versions |

## Design rules

1. **Append-only audit.** `audit_events` rows carry `prev_hash` and `record_hash` (SHA-384 over the
   canonical event JSON and the previous hash). Triggers `audit_events_immutable` (UPDATE/DELETE)
   and `audit_events_no_truncate` reject modification at the database level with SQLSTATE 42501;
   `GET /api/audit/verify` and `python -m app.cli verify-audit` recompute the chain.
2. **No secrets in tables.** Passwords are Argon2id hashes; session tokens are stored only as
   SHA-384 hashes; `cryptographic_keys` holds public keys, fingerprints and a `storage_reference`
   to the sealed keystore file, never private key material. The audit writer scrubs secret-bearing keys.
3. **Bulk evidence outside the database.** Frames, observations, datasets and packages live in the
   storage directory; the database holds their paths, sizes and SHA-384 hashes.
4. **Every observation is recorded, accepted or not.** `observation_metadata` stores validity,
   `accepted`, rejection reasons and flags so rejected data can be inspected (Data Inspector).
5. **Versioned configuration.** Experiments reference an immutable `scenario_versions` row and
   store the configuration SHA-384, seed and model versions used, so a run can be reproduced.
6. **Decision receipts are integrity-protected.** Each receipt stores a 96-hex-character SHA-384
   `record_hash`; `GET /api/receipts/{id}` recomputes it (`integrity.match`).
7. **Idempotent commands.** `idempotency_records` stores the response for an `Idempotency-Key`.

## Migrations and upgrades

* `alembic_version` records the revision; startup check PF-03 compares it with the code's head and
  confirms the audit triggers exist.
* New releases add new Alembic revisions; `migrate` is run before starting the new version (the
  container entrypoint does this automatically). See ADMINISTRATOR_MANUAL §Updates.

## Backup

`scripts/backup.sh` (pg_dump custom format + storage archive + SHA-384 sums) and
`scripts/restore.sh` (checksum verification, `pg_restore --clean`, storage restore, audit chain
verification). Tested in VV-020 and in this release's deployment checks (TEST_REPORT).
