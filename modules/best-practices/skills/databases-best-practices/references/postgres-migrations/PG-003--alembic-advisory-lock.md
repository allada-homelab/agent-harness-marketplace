---
type: Best-Practice Rule
title: Serialize concurrent migrators with an advisory lock in Alembic's `env.py`
description: "Serialize concurrent migrators with `pg_advisory_xact_lock` inside Alembic's transaction (or session-level `pg_advisory_lock` + `try/finally: unlock` when using `autocommit_block()`), honoring `context.config.attributes[\"url\"]`."
tags: [migrations, concurrency]
x-bp-when: alembic
---

**What.** Alembic's `env.py` acquires a Postgres advisory lock before
calling `context.run_migrations()`. Use `pg_advisory_xact_lock(<key>)`
when every migration stays in one transaction, or a **session-level**
`pg_advisory_lock(<key>)` paired with `try/finally: pg_advisory_unlock(<key>)`
whenever any migration uses `autocommit_block()` (PG-015, PG-016) or
`transaction_per_migration=True`. Honor `context.config.attributes.get("url")`
so tests (PG-005) can inject a disposable database URL, and prefer a sync
`psycopg` engine in `env.py` (or guard against a running event loop if
driving an async engine).

**Why.** Replicas or deploy hooks that start `alembic upgrade head`
together without a lock all read the same `alembic_version` and race on
the same `CREATE TABLE`, failing the deploy. A transaction-scoped lock
(`pg_advisory_xact_lock`) releases automatically on `COMMIT`/`ROLLBACK` —
which is normally ideal, *except* that `autocommit_block()` unconditionally
commits the transaction mid-run (PG-015), silently dropping a
transaction-scoped lock before the rest of the migration runs. A
session-level `pg_advisory_lock` held on the migration connection stays
held across `autocommit_block()` commits and is released both by the
`finally:` block and automatically by Postgres if the connection drops.
Calling `asyncio.run()` unconditionally inside `env.py` crashes with
`RuntimeError: asyncio.run() cannot be called from a running event loop`
when tests call `alembic.command.upgrade()` from inside an async test
([PY-042](../../../python-best-practices/references/async/PY-042--asyncio-run-top-level.md)); using
sync `psycopg` v3 (PG-019) in `env.py` avoids an event loop altogether.

Sources: <https://www.postgresql.org/docs/18/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS>,
<https://www.postgresql.org/docs/18/explicit-locking.html#ADVISORY-LOCKS>

> Obtains an exclusive session-level advisory lock, waiting if necessary.
> — PostgreSQL 18.6 docs

> Transaction-level lock requests, on the other hand, behave more like regular lock requests: they are automatically released at the end of the transaction, and there is no explicit unlock operation.
> — PostgreSQL 18.6 docs

**How.** `migrations/env.py`, online mode (offline mode emits SQL without
connecting, so there is nothing to lock). With `psycopg` v3 (PG-019),
`env.py` runs synchronously on the same driver the async app uses:

```python
from alembic import context
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.models import Base
from app.settings import Settings

# Fixed 64-bit key unique to this app's migrations, shared by every migrator.
MIGRATION_LOCK_KEY = 7_310_001


def run_migrations_online() -> None:
    # Honor programmatic test URLs (PG-005); fall back to app settings.
    url = context.config.attributes.get("url") or Settings().database_url()
    # NullPool: a migration run is one connection, once; nothing to pool.
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            # Session-level lock stays held across autocommit_block() (PG-015/016)
            # and transaction_per_migration=True; Postgres also frees it on disconnect.
            connection.execute(
                text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY}
            )
            connection.commit()
            try:
                context.configure(
                    connection=connection,
                    target_metadata=Base.metadata,
                    compare_type=True,
                    compare_server_default=True,
                    transaction_per_migration=True,
                )
                context.run_migrations()
            finally:
                connection.rollback()
                connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY}
                )
                connection.commit()
    finally:
        engine.dispose()
```

If the project uses `asyncpg` only (`alembic init -t async`,
[FAPI-072](../../../fastapi-best-practices/references/async-db/FAPI-072--alembic-over-create-all.md)),
accept an existing `connection` via `context.config.attributes.get("connection")`
when called from an async test instead of calling nested `asyncio.run()`.
Run migrations in a dedicated pre-start/init job
([COMPOSE-012](../../../containers-best-practices/references/compose/COMPOSE-012--init-work-pre-start.md)),
not from `lifespan` on every replica.

**When NOT to apply.** Never pass a migration connection through PgBouncer
in transaction pooling mode: session-level advisory locks require a direct
connection (or session-mode pooler). A blocking lock has no deadline — set
`lock_timeout` ([PG-014](../postgres-connections/PG-014--postgres-timeouts.md)) if a deploy
must fail fast rather than wait behind a stuck migrator. If you never use
`autocommit_block()` or `transaction_per_migration`, `pg_advisory_xact_lock`
inside `with context.begin_transaction():` is shorter and needs no
`unlock`.
