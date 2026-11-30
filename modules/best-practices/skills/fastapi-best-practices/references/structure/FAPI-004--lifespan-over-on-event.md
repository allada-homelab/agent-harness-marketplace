---
type: Best-Practice Rule
title: Use a `lifespan` context manager for startup/shutdown; never `@app.on_event`
description: Use a `lifespan` context manager for startup/shutdown; never `@app.on_event`.
tags: [deprecation, graceful-shutdown]
---

**What.** All startup and shutdown logic (DB pool init, model loading,
cache warming) lives in a single `@asynccontextmanager` `lifespan`
function passed to `FastAPI(lifespan=lifespan)`. Code before `yield` runs
at startup; code after runs at shutdown.

**Why.** `@app.on_event("startup")` / `@app.on_event("shutdown")` are
deprecated, and — the real footgun — they are **silently ignored** when a
`lifespan=` is also provided. A codebase that mixes the two drops the
event handlers with no error. `lifespan` also keeps paired setup/teardown
co-located, removing the globals you'd otherwise need to pass a pool from
startup to shutdown.

**How.**

```python
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from fastapi import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = await create_pool(settings.db_url)
    app.state.pool = pool
    try:
        yield
    finally:
        await pool.close()

app = FastAPI(lifespan=lifespan)
```

Pair `lifespan` with an app factory (`FAPI-099`), typed lifespan state
(`FAPI-094`), and an explicit graceful-shutdown timeout (`FAPI-100`,
[DOCKER-006](../../../containers-best-practices/references/dockerfile/DOCKER-006--pid1-init.md))
so `finally:` always completes before `SIGKILL`.

**When NOT to apply.** Never for new code. Existing `@app.on_event`
handlers are the one case where it's already wired — migrate them, and do
it *before* introducing a `lifespan` (or the events will vanish).
