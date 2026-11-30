---
type: Best-Practice Rule
title: Use `TestClient` for sync tests, `httpx.AsyncClient` + `ASGITransport` for async
description: Use `TestClient` for sync tests, `httpx.AsyncClient` + `ASGITransport` (with an `asyncio` `anyio_backend` fixture) for async; use `raise_server_exceptions=False` when testing 500 handlers.
tags: [testing, asyncio]
x-bp-when: tests
---

**What.** Use `fastapi.testclient.TestClient` in ordinary synchronous test
functions. When the test itself must `await` (async DB assertions, async
fixtures), switch to
`httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")`
inside an async test.

**Why.** `TestClient` drives the ASGI app through a worker thread and
can't be `await`ed; using it from inside an `async def` test attaches the
app to a different event loop than the test, producing intermittent
`RuntimeError: Task got Future attached to a different loop`. The
`AsyncClient` + `ASGITransport` pair runs in-process on the test's own
loop with no network.

**How.**

```python
import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def anyio_backend() -> str:
    # Restrict anyio tests to asyncio; avoids failing on trio with asyncio-only DB drivers.
    return "asyncio"


@pytest.mark.anyio
async def test_create_item(app: FastAPI) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/items/", json={"name": "foo"})
    assert resp.status_code == 201
```

When testing custom `500` exception handlers (FAPI-052), pass
`raise_server_exceptions=False` to `TestClient(app, raise_server_exceptions=False)`
(or `ASGITransport(app=app, raise_app_exceptions=False)`) so the client
returns the `500` response instead of re-raising the server exception
into pytest.

**When NOT to apply.** Synchronous tests of synchronous behavior — reach
for `TestClient`, it's simpler and you don't need the async ceremony.
