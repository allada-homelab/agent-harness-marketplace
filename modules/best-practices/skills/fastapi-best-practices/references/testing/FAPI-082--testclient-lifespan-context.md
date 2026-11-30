---
type: Best-Practice Rule
title: Enter `TestClient(app)` as a context manager (or `LifespanManager` as `manager.app`) so `lifespan` runs in tests
description: Enter `TestClient(app)` as a context manager, or `async with LifespanManager(app) as manager:` passing `ASGITransport(app=manager.app)`, so `lifespan` and yielded state run in tests.
tags: [testing]
x-bp-when: tests
---

**What.** Use `with TestClient(app) as client:` rather than a bare
`client = TestClient(app)` so the app's `lifespan` startup/shutdown runs
during the test. For `httpx.AsyncClient`, enter
`async with LifespanManager(app) as manager:` and pass
`ASGITransport(app=manager.app)` — **not** bare `app`.

**Why.** The bare constructor does not trigger `lifespan`, causing
`AttributeError` on `app.state.x` or half-initialized state. With
`asgi-lifespan`, passing bare `app` instead of `manager.app` to
`ASGITransport` drops the ASGI `scope["state"]` dictionary yielded by a
typed `lifespan` (`TypedDict` state, FAPI-094) — requests then fail with
`KeyError` even though `lifespan` ran.

**How.**

```python
from asgi_lifespan import LifespanManager
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient


def test_health(app: FastAPI) -> None:
    with TestClient(app) as client:        # runs lifespan
        assert client.get("/healthz").status_code == 200


@pytest.mark.anyio
async def test_health_async(app: FastAPI) -> None:
    async with LifespanManager(app) as manager:
        # Pass manager.app (not bare app) so yielded lifespan TypedDict state (FAPI-094) propagates!
        transport = ASGITransport(app=manager.app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/healthz")
    assert resp.status_code == 200
```

**When NOT to apply.** An app with no `lifespan` (or whose lifespan does
nothing the test touches) doesn't strictly need the `with` form — but
using it costs nothing and keeps tests robust if a lifespan is added
later.
