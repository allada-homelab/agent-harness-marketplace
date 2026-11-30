---
type: Best-Practice Rule
title: Build the app in a `create_app(settings)` factory, not at module import time
description: Build the app in a `create_app(settings)` factory (run via `uvicorn --factory`), not at module import time, so tests can inject settings into `lifespan` cleanly.
tags: [testing, configuration]
---

**What.** Construct and configure `FastAPI` inside a factory function
`create_app(settings: Settings | None = None) -> FastAPI` that wires
`lifespan`, middleware, exception handlers, and routers against the
passed `settings` (falling back to `load_settings()` only when
`settings is None`). Run Uvicorn with `--factory`
(`uvicorn app.main:create_app --factory`), or expose a top-level
`app = create_app()` only in a dedicated ASGI entrypoint module that
tests do not import.

**Why.** Module-level `app = FastAPI(lifespan=lifespan)` has two
recurring failure modes:

1. **`app.dependency_overrides` cannot reach `lifespan`.** Startup code
   in `lifespan` reads settings before any route dependency runs
   (FAPI-021), so tests against a module-level `app` either connect to
   the real database or rely on fragile env-var mutation before import.
2. **Cross-test state leakage.** Every test shares one `app.state` and
   one `app.dependency_overrides` dict; forgetting to clear an override
   or running tests under `pytest-xdist` causes order-dependent failures.

An app factory gives each test fixture a fresh, isolated `FastAPI`
instance configured with explicit `Settings(_env_file=None, ...)`
values.

**How.**

```python
# app/main.py
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.routers import items
from app.settings import Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = cfg
        # initialize DB engine, HTTP client, telemetry using cfg (FAPI-004, FAPI-071)
        yield

    app = FastAPI(title="My Service", lifespan=lifespan)
    # Register exception handlers (FAPI-050..052, API-003), routers (FAPI-001),
    # and middleware (outermost added last, OBS-004).
    app.include_router(items.router, prefix="/v1")
    return app
```

```bash
# Production / local server
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
```

```python
# tests/conftest.py
@pytest.fixture
def app() -> FastAPI:
    test_settings = Settings(_env_file=None, db_url="postgresql+psycopg://...", secret_key="test")
    return create_app(test_settings)
```

**When NOT to apply.** Throwaway single-file prototypes or minimal
examples under ~50 lines with no `lifespan` resources and no test suite.
