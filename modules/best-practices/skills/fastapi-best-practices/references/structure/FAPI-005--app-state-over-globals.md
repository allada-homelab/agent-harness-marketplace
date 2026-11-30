---
type: Best-Practice Rule
title: Share startup-created resources via `app.state`, not module-level globals
description: Share startup-created resources via `app.state`, not module-level globals.
tags: [concurrency, testing]
---

**What.** Resources created in `lifespan` (connection pools, loaded
models, HTTP clients) attach to `app.state` (`app.state.pool = pool`) and
are read in routes via `request.app.state.pool`.

**Why.** Module-level globals defeat test isolation (every test must
remember to reset them). `app.state` is scoped to the application
instance, which makes the lifetime explicit and lets tests mount a
configured app.

An HTTP client is the usual case: `httpx.get()` or a per-request
`AsyncClient()` opens a new connection (TCP and TLS) for every call, while
one client created in `lifespan` reuses pooled connections (httpx: "HTTPX
has to establish a new connection for every single request" with the
top-level API; [clients](https://www.python-httpx.org/advanced/clients/)).
Create it once in `lifespan` (FAPI-094 shows a typed version) and close it
by exiting its `async with`.

`app.state` is still per-process. With `--workers N`, each worker runs
its own lifespan and holds its own copy. A counter or cache you mutate
there silently diverges across workers, exactly like a global. Keep
state that must be shared across workers in an external store (Redis,
the database). Use `app.state` only for per-process *handles* such as
pools and clients.

**How.**

```python
# in lifespan
app.state.redis = await create_redis_pool(settings.redis_url)

# in a route
from fastapi import Request

@router.get("/cached")
async def cached(request: Request):
    redis = request.app.state.redis
    ...
```

Prefer a dependency that reads from `app.state` so routes don't all take
a bare `Request` (`async def get_redis(request: Request): return request.app.state.redis`).

**When NOT to apply.** Truly process-global, immutable constants
(compiled regexes, static lookup tables) are fine as module globals —
`app.state` is for per-app *resources* with a lifecycle, not for
constants.
