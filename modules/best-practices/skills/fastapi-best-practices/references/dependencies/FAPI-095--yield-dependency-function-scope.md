---
type: Best-Practice Rule
title: Use `Depends(scope="function")` when a `yield` dependency must close before the response is sent
description: Use `Depends(fn, scope="function")` when a `yield` dependency must close before the response is sent (the default closes after it).
tags: [error-handling, performance]
x-bp-requires: fastapi>=0.121.1
---

**What.** Since FastAPI 0.118.0, the code after `yield` in a dependency
runs *after* the response is sent; that is the default
`scope="request"`. When the path operation is the only user of the
resource (a pooled connection, a lock), declare the dependency with
`Depends(fn, scope="function")`. FastAPI then runs the exit code when the
path operation function returns, before the response is sent.

**Why.** With the default scope, the dependency holds its resource for
the whole response, including a slow client reading a `StreamingResponse`
or a large body. A pooled connection held through the send is
unavailable to other requests, so slow clients can drain the pool. The
order, measured on FastAPI 0.162.0 with a `StreamingResponse`: default
scope runs `open, stream, close`; `scope="function"` runs
`open, close, stream`.

**How.**

```python
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


Db = Annotated[AsyncSession, Depends(get_db, scope="function")]


@app.get("/report")
async def report(db: Db) -> StreamingResponse:
    # Read before returning; scope="function" returns the connection to the pool
    # before the client starts draining the stream.
    names = list((await db.scalars(select(Item.name))).all())
    return StreamingResponse(f"{name}\n" for name in names, media_type="text/plain")
```

(If using SQLite instead of Postgres, never open a fresh
`sqlite3.connect()` per request or block the event loop with sync
`sqlite3` — see
[SQLITE-022](../../../databases-best-practices/references/sqlite-connections/SQLITE-022--sqlite-blocking-asyncio-batch-alembic.md).)

**When NOT to apply.** Keep the default when the response itself reads
from the resource (a stream that pulls rows from the session). That is
the case 0.118.0 changed the default for, and closing early breaks it.
Sub-dependencies of a default-scoped dependency must also be
request-scoped. A function-scoped dependency can depend on either.
For top-level (parameterless) dependencies, use 0.121.1 or later: that
release fixed `scope="function"` for them.
