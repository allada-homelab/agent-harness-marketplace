---
type: Best-Practice Rule
title: Never use a sync SQLAlchemy `Session` inside an `async def` route
description: Never use a sync SQLAlchemy `Session` inside an `async def` route; inject an `AsyncSession` from a lifespan-owned `async_sessionmaker` and handle `None` as 404.
tags: [asyncio, sql]
x-bp-when: sqlalchemy
generated: {by: "process:defect-fix", at: "2026-12-21T04:34:47.869474Z"}
---

**What.** An `async def` handler must not call a synchronous
`sqlalchemy.orm.Session` (`session.execute(...)` on a sync session). Use
`AsyncSession` from an `async_sessionmaker(expire_on_commit=False)`
(PG-018) attached to an engine created in `lifespan` (FAPI-071) with
an async driver (`postgresql+psycopg://` default or
`postgresql+asyncpg://` per
[PG-019](../../../databases-best-practices/references/postgres-connections/PG-019--psycopg-vs-asyncpg-pgbouncer.md)),
or make the handler a `def` so FastAPI runs it in the thread pool.

**Why.** A sync DB call inside `async def` blocks the event loop for the
whole round-trip — every other concurrent request stalls behind it. It's
the single most common FastAPI performance bug, and it's silent: a
single-request test passes fine and the app only falls over under
concurrent load. (This is the DB-specific case of FAPI-040 and
[PY-041](../../../python-best-practices/references/async/PY-041--blocking-io-in-async.md); for
SQLite in async apps, see
[SQLITE-022](../../../databases-best-practices/references/sqlite-connections/SQLITE-022--sqlite-blocking-asyncio-batch-alembic.md).)

**How.**

```python
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("/items/{item_id}")
async def get_item(item_id: int, db: DbSession) -> ItemOut:
    item = await db.get(Item, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    return ItemOut.model_validate(item)
```

Create the engine and `async_sessionmaker` inside `lifespan` (FAPI-071,
PG-018), never at module import time. For a legacy sync-only data
layer, wrap the call: `await run_in_threadpool(sync_query, ...)`.

**When NOT to apply.** A fully synchronous app where every route is `def`
(FastAPI threads them) is internally consistent and fine — the rule is
specifically against *mixing* a sync session into an `async def` route.
