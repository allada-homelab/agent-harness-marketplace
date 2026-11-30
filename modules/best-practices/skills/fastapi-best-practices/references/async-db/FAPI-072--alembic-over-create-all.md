---
type: Best-Practice Rule
title: Manage schema with Alembic; don't call `create_all()` in production
description: Manage schema with async Alembic (`alembic init -t async`) in a pre-deploy step; don't call `create_all()` in production.
tags: [migrations, schema]
x-bp-when: sqlalchemy
---

**What.** `Base.metadata.create_all()` is fine for a SQLite demo or a
quickstart. Production schema changes go through Alembic migration
scripts (initialized with the async template when using an async engine)
run before the app starts.

**Why.** `create_all()` is purely additive — it creates missing tables
but never alters or drops existing columns. A renamed or retyped column
silently coexists with the old one, so a breaking schema change that
should block the deploy is instead skipped, leaving the app running
against an inconsistent schema. Alembic makes each change an explicit,
reviewable, ordered migration.

**How.**

```bash
alembic init -t async alembic
alembic revision --autogenerate -m "add users.last_login"
alembic upgrade head        # run in CI/CD before starting the app
```

Run migrations as a **single** pre-deploy step — not from `lifespan`, and
not once per replica. With multiple pods (FAPI-090), N replicas each
running `upgrade head` on startup race each other; use a dedicated
one-shot job (a Kubernetes `Job`, init container, or Compose
`service_completed_successfully` per
[COMPOSE-012](../../../containers-best-practices/references/compose/COMPOSE-012--init-work-pre-start.md))
serialized with an advisory lock
([PG-003](../../../databases-best-practices/references/postgres-migrations/PG-003--alembic-advisory-lock.md)).
Verify migrations against models
([PG-004](../../../databases-best-practices/references/postgres-migrations/PG-004--migration-model-drift-test.md))
and test upgrade/downgrade round-trips
([PG-005](../../../databases-best-practices/references/postgres-migrations/PG-005--migration-round-trip-test.md)).
Remove any `create_all()` from `lifespan` once Alembic is wired.

**When NOT to apply.** Throwaway prototypes, SQLite-backed demos, and
test fixtures where the schema is recreated from scratch each run —
`create_all()` is the simpler choice there.
