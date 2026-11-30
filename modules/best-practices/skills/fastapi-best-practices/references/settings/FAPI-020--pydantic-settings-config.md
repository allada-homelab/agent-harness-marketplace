---
type: Best-Practice Rule
title: Use `pydantic-settings` `BaseSettings` for config, not scattered `os.getenv`
description: Use `pydantic-settings` `BaseSettings` for config, not scattered `os.getenv` (pass `_env_file=None` in tests).
tags: [configuration, environment-variables]
---

**What.** Application config (DB URL, secret key, feature flags, external
service URLs) lives in a `class Settings(BaseSettings)` with typed
fields. `pydantic-settings` reads env vars and `.env` files, validates
types, and rejects a missing required value at startup.

**Why.** `os.getenv("DATABASE_URL")` returns `str | None` with no
validation. A misconfigured deployment hands `None` to the engine and
crashes on the first query — at request time, on a user, not at boot.
`BaseSettings` fails fast with a clear validation error before the app
serves anything, turning a 3 a.m. incident into a failed deploy.

**How.**

```python
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="APP_")
    db_url: SecretStr
    secret_key: SecretStr
    debug: bool = False
```

`pydantic-settings` is a separate package since Pydantic v2 — add it
explicitly (`uv add pydantic-settings`); it is not in `pydantic` core.
In tests, pass `_env_file=None` (`Settings(_env_file=None, ...)`) so a
developer's local `.env` file cannot leak into test assertions.

**When NOT to apply.** A one-off script reading a single env var doesn't
need a settings class. The rule is for the application's configuration
surface, not every individual `getenv`.
