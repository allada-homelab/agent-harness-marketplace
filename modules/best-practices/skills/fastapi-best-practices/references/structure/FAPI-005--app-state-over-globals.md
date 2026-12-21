---
type: Best-Practice Rule
title: Share startup-created resources with lifespan dependencies, not module-level globals
description: Create startup resources (pools, clients, models) in a `Depends(factory, scope="lifespan")` dependency, not module-level globals; below FastAPI 0.166 yield them as typed lifespan state (FAPI-094).
tags: [concurrency, testing]
x-bp-requires: fastapi>=0.166.0
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:32.239913Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:32.239913Z", x-bp-against: "FastAPI 0.168.3 (be154114d8e4)"}
sources:
  - {id: "fastapi-lifespan", resource: "https://github.com/fastapi/fastapi/blob/be154114d8e4/docs/en/docs/advanced/lifespan.md"}
  - {id: "fastapi-release-notes", resource: "https://github.com/fastapi/fastapi/blob/be154114d8e4/docs/en/docs/release-notes.md"}
  - {id: "fastapi-testing-lifespan", resource: "https://github.com/fastapi/fastapi/blob/be154114d8e4/docs/en/docs/advanced/testing-lifespan.md"}
---

**What.** Resources created at startup (connection pools, loaded models,
HTTP clients) come from a lifespan dependency:
`Depends(factory, scope="lifespan")`. FastAPI calls the factory once at
startup, injects the value into every route or dependency that declares
it, and runs the cleanup after `yield` at shutdown. Do not keep them in
module-level globals.

**Why.** Module-level globals defeat test isolation (every test must
remember to reset them). A lifespan dependency belongs to the application
instance, which makes the lifetime explicit, and tests replace it with
`app.dependency_overrides[factory]`, set before entering
`with TestClient(app)`. FastAPI 0.166.0 (2026-12-09) added lifespan
dependencies, and the docs now recommend them for startup and shutdown
logic.

An HTTP client is the usual case: `httpx.get()` or a per-request
`AsyncClient()` opens a new connection (TCP and TLS) for every call, while
one client created at startup reuses pooled connections (httpx: "HTTPX
has to establish a new connection for every single request" with the
top-level API; [clients](https://www.python-httpx.org/advanced/clients/)).
Create it once in the lifespan dependency and close it by exiting its
`async with`.

A lifespan dependency is still per-process. With `--workers N`, each
worker runs its own startup and holds its own copy (the FastAPI docs: "each
worker has its own client"). A counter or cache you mutate there silently
diverges across workers, exactly like a global. Keep state that must be
shared across workers in an external store (Redis, the database). Use a
lifespan dependency only for per-process *handles* such as pools and
clients.

**How.**

```python
from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI


async def github_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url="https://api.github.com") as client:
        yield client  # cleanup runs at shutdown


GitHub = Annotated[httpx.AsyncClient, Depends(github_client, scope="lifespan")]
app = FastAPI()


@app.get("/release")
async def release(github: GitHub) -> dict:
    response = await github.get("/repos/fastapi/fastapi/releases/latest")
    return response.json()
```

Give each request its own database session from a regular dependency (the
FastAPI docs: share the engine or pool, "give each request its own
database session"); put only the engine or pool behind `scope="lifespan"`.

Below FastAPI 0.166, or in an app that already passes a `lifespan=`
handler (which FastAPI still supports), yield the resources from the
handler as typed lifespan state and read them through one dependency
(FAPI-094).

**When NOT to apply.** Truly process-global, immutable constants
(compiled regexes, static lookup tables) are fine as module globals —
lifespan dependencies are for per-app *resources* with a lifecycle, not
for constants.
