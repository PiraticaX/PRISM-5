# database/

PostgreSQL 16. The schema is created by Alembic: `backend/migrations/versions/0001_initial.py`
(`python -m app.cli migrate`). The generated table reference is
documentation/DATABASE_SCHEMA_GENERATED.md and the design rationale is documentation/DATABASE_DESIGN.md.
The audit table is protected by the `audit_events_immutable` trigger created in that migration.
