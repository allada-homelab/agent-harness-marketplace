---
type: Best-Practice Rule
title: Create one async engine and `async_sessionmaker` per process, in `lifespan` — not per request
description: Create one async engine and `async_sessionmaker` per process in `lifespan` (never per request), with per-replica pool sizing and driver timeouts (`PG-001`, `PG-014`, `PG-019`).
tags: [asyncio, sql, resource-limits]
x-bp-when: sqlalchemy
---

**What.** `create_async_engine(...)` owns a connection pool. Create the
engine and its `async_sessionmaker(expire_on_commit=False)` once at
startup (in `lifespan`, stored on `app.state` or yielded in a
`TypedDict` per FAPI-094) and dispose the engine on shutdown. Size the
pool conservatively per replica per
[PG-001](../../../databases-best-practices/references/postgres-connections/PG-001--connection-pool-sizing.md)
and configure driver-appropriate timeouts per
[PG-014](../../../databases-best-practices/references/postgres-connections/PG-014--postgres-timeouts.md)
and [PG-019](../../../databases-best-practices/references/postgres-connections/PG-019--psycopg-vs-asyncpg-pgbouncer.md).
Never call `create_async_engine` inside the per-request session
dependency.

**Why.** Creating an engine per request throws away and rebuilds the pool
every time, so each request opens a fresh TCP (and TLS) connection to the
database — adding latency and, under load, exhausting the database's
connection limit. Conversely, an oversized per-process `pool_size`
(e.g. `20`) multiplied across replicated pods (FAPI-090) exhausts
Postgres `max_connections` — follow
[PG-001](../../../databases-best-practices/references/postgres-connections/PG-001--connection-pool-sizing.md)
(`pool_size=5, max_overflow=10` as a starting budget, adjusted for
replica count).

**How.**

```python
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_async_engine(
        settings.db_url.get_secret_value(),  # postgresql+psycopg://... (PG-019)
        pool_size=5,                         # sized per replica (PG-001)
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_timeout=30,
        # psycopg v3 uses `options`; asyncpg uses `server_settings` (PG-014)
        connect_args={
            "options": "-c statement_timeout=10000 -c lock_timeout=5000 -c idle_in_transaction_session_timeout=30000"
        },
    )
    app.state.engine = engine
    app.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield
    finally:
        await engine.dispose()


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session
```

**When NOT to apply.** Tests sometimes build a throwaway engine per test
module against a temp database — that's a deliberate isolation choice, not
the per-*request* anti-pattern this rule targets.
