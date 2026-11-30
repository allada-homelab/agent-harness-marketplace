---
type: Best-Practice Rule
title: Wrap `Settings()` in `@lru_cache` and inject it via `Depends`
description: Cache `Settings()` in `@lru_cache` and inject via an `async def` dependency (or `create_app(settings)` for `lifespan`).
tags: [configuration, caching]
---

**What.** Define `@lru_cache` `def get_settings() -> Settings: return
Settings()` and inject it as `Annotated[Settings, Depends(get_settings)]`.
Don't instantiate `Settings()` at module import time or per request.

**Why.** Module-level instantiation freezes config at import, so tests
can't override env vars after the import runs. Per-request instantiation
re-reads and re-validates the `.env` file on every call. `@lru_cache`
gives a process-singleton that's still injectable — and overridable in
tests via `app.dependency_overrides[get_settings]`.

**How.**

```python
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from pydantic import SecretStr


@lru_cache
def load_settings() -> Settings:
    return Settings()


# async def avoids AnyIO threadpool dispatch for a trivial cache hit (FAPI-098)
async def get_settings() -> Settings:
    return load_settings()


@router.get("/info")
async def info(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, bool]:
    return {"debug": settings.debug}


# in tests — _env_file=None blocks local .env leakage
async def override_settings() -> Settings:
    return Settings(
        _env_file=None,
        db_url=SecretStr("postgresql+psycopg://test:test@localhost/test"),
        secret_key=SecretStr("test-secret"),
    )


app.dependency_overrides[get_settings] = override_settings
```

The override has two limits:

- **It reaches only `Depends` consumers.** `lifespan` and any direct
  `load_settings()` call still get the real settings, so the pool that
  lifespan opens connects to the production `db_url` even while routes
  see the override. For code that runs at startup, build the app from a
  factory, `create_app(settings)` (FAPI-099), and pass test settings to
  the factory.
- **The cache freezes config at first call, just like a module-level
  instance.** A test that changes env vars with `monkeypatch.setenv`
  must call `load_settings.cache_clear()` afterwards, or it keeps the old
  values.

**When NOT to apply.** Config that must hot-reload at runtime (rare for a
typical web service) shouldn't be cached — but reach for a deliberate
reload mechanism, not per-request re-parsing.
