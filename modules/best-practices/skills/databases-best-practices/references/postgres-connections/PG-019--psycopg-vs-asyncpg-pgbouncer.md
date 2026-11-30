---
type: Best-Practice Rule
title: Choose `psycopg` v3 (default) vs `asyncpg` deliberately, and disable prepared statements behind PgBouncer transaction pooling
description: Choose `psycopg` v3 (default single sync+async driver) vs `asyncpg` deliberately, match `connect_args` to the driver, and disable client prepared statements behind PgBouncer transaction pooling (`prepare_threshold=None` / `statement_cache_size=0`).
tags: [dependencies, compatibility]
x-bp-when: postgres
---

**What.** Pick one PostgreSQL driver deliberately and configure
`connect_args` for that driver:

- **`psycopg` v3 (`postgresql+psycopg://`, recommended default):** one
  driver works in both sync (Alembic, CLI scripts) and async (FastAPI,
  SQLAlchemy `create_async_engine`), supports libpq `options` (PG-014),
  and avoids maintaining two separate Postgres drivers.
- **`asyncpg` (`postgresql+asyncpg://`):** higher raw single-connection
  throughput, async-only (so Alembic needs an async `env.py` or a second
  sync driver), and uses `server_settings` (not `options`) for Postgres
  GUCs.

Behind PgBouncer in **transaction** pooling mode, pair `NullPool`
(PG-001) with disabled client-side prepared statements:
`prepare_threshold=None` for `psycopg` v3, or `statement_cache_size=0`
for `asyncpg`.

**Why.** Mixing driver assumptions causes immediate runtime crashes:
`asyncpg` rejects `connect_args={"options": ...}` with `TypeError`, while
passing an `asyncpg` URL to sync `sqlalchemy.create_engine()` fails with
`InvalidRequestError`. Behind PgBouncer in transaction mode, consecutive
transactions on the same client socket can be routed to different backend
Postgres sessions; driver-side prepared statements then fail sporadically
with `DuplicatePreparedStatementError` or `prepared statement "..." does
not exist` because backend session B does not know what session A prepared.

Sources: <https://www.psycopg.org/psycopg3/docs/advanced/prepare.html>,
<https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.asyncpg>,
<https://www.pgbouncer.org/faq.html>

> When using PgBouncer in transaction pooling mode, prepared statements may not work unless PgBouncer protocol-level prepared statement support is configured, or prepared statements are disabled on the client (`prepare_threshold=None` in psycopg, `statement_cache_size=0` in asyncpg).
> — psycopg / SQLAlchemy / PgBouncer docs (summary)

**How.** Behind PgBouncer in transaction pooling mode:

```python
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool


# psycopg v3 behind PgBouncer transaction pooling
def make_pgbouncer_psycopg_engine(url: str) -> AsyncEngine:
    return create_async_engine(
        url,  # postgresql+psycopg://...
        poolclass=NullPool,
        connect_args={"prepare_threshold": None},  # disable automatic prepared statements
    )


# asyncpg behind PgBouncer transaction pooling
def make_pgbouncer_asyncpg_engine(url: str) -> AsyncEngine:
    return create_async_engine(
        url,  # postgresql+asyncpg://...
        poolclass=NullPool,
        connect_args={"statement_cache_size": 0},  # disable asyncpg prepared-statement cache
    )
```

Don't send the PG-014 timeouts as startup parameters (`options` /
`server_settings`) through PgBouncer: by default it rejects any startup
parameter it doesn't track, and one listed in `ignore_startup_parameters` is
silently dropped. Set them on the role instead, so every server connection
starts with them:

```sql
ALTER ROLE app SET statement_timeout = '30s';
ALTER ROLE app SET lock_timeout = '5s';
ALTER ROLE app SET idle_in_transaction_session_timeout = '60s';
```

For `psycopg` v3 in production, install `psycopg[binary]` (or `psycopg[c]`
when building with `libpq-dev`) so it uses the C/libpq extension rather
than the pure-Python fallback.

**When NOT to apply.** Direct connections to PostgreSQL (no PgBouncer) or
PgBouncer in session pooling mode benefit from driver-side prepared
statements — leave `prepare_threshold` / `statement_cache_size` at their
defaults there. PgBouncer ≥1.21 supports protocol-level prepared
statements (`max_prepared_statements > 0`), which can re-enable them once
verified in your environment.
