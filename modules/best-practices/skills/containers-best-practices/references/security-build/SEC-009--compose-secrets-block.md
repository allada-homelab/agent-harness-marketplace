---
type: Best-Practice Rule
title: Use the compose `secrets:` block, not environment variables
description: Use Compose's `secrets:` block (mounted as files under `/run/secrets/`) instead of `environment:` for any sensitive value — env vars leak via `docker inspect`, `/proc/<pid>/environ`, and logs. `file:` secrets are world-readable `0444` bind mounts; `uid`/`gid`/`mode` are ignored for them.
tags: [secrets, configuration]
x-bp-when: compose
---

**What.** For services that need credentials at runtime, declare them as
top-level `secrets:` and reference them from the service's `secrets:`
list. Compose mounts each one as a read-only file at `/run/secrets/<name>`.
Applications read the value from the file path, not from an env var.

**Why.** Environment variables leak through three independent channels,
all of which are easy to forget:

1. **`docker inspect <container>`** — anyone with Docker socket access sees every env var.
2. **`/proc/<pid>/environ`** — readable by any process in the same UID, and by `root` regardless. A compromised co-tenant or a debug-exec into the container exposes the env.
3. **Logs and errors** — many frameworks dump env on crash; many CI logs print the env at startup. Anything ever printed to a log lives forever.

File-mounted secrets bypass all three: they don't appear in `docker
inspect`, they're not in `/proc/<pid>/environ`, and they don't get
trivially logged. They are **not** access-controlled inside the
container, though: a `file:`-sourced secret is a bind mount of the host
file, mounted with the default mode `0444` — readable by every user in
the container — and Compose **silently ignores** `uid`, `gid` and `mode`
for `file:` sources (they are only implemented for `environment:`
sources). Treat the secret as readable by any process in the container,
and keep the host file itself `0600`/`0400`.

**How.**

```yaml
# compose.yml
services:
  api:
    build: .
    secrets:
      - postgres_password
      - jwt_secret
      - openai_api_key
    # Pydantic-settings, dynaconf, etc. can read directly from /run/secrets/*
    environment:
      SECRETS_DIR: /run/secrets   # tell the app where to look (non-secret pointer)

secrets:
  postgres_password:
    environment: POSTGRES_PASSWORD   # sources value from compose env / .env
  jwt_secret:
    environment: JWT_SECRET
  openai_api_key:
    file: ./secrets/openai_api_key   # or read from a host file
```

Application side, with [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/#secrets):

```python
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    postgres_password: str
    jwt_secret: str
    openai_api_key: str

    model_config = SettingsConfigDict(secrets_dir="/run/secrets")
```

Then override the source-priority order so file-secrets always win, even
if an env var of the same name leaks in:

```python
@classmethod
def settings_customise_sources(cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings):
    return init_settings, file_secret_settings, env_settings, dotenv_settings   # files beat env, env beats .env
```

Keep `env_settings` ahead of `dotenv_settings`: the default order is
init, then "Environment variables", then "Variables loaded from a dotenv
(`.env`) file", then secrets
([Field value priority](https://docs.pydantic.dev/latest/concepts/pydantic_settings/#field-value-priority)).
Swapping those two lets a stale `.env` silently override the real
environment.

The `secrets:` block also accepts:

- `environment: VAR` — pull from compose's env at parse time (least secure of the three; OK for dev). The only source where the long-syntax `uid` / `gid` / `mode` take effect.
- `file: ./path` — read from a host file; bind-mounted, `0444`, `uid`/`gid`/`mode` ignored.
- `external: true` — reference a secret managed outside compose. Swarm only: plain `docker compose up` without Swarm rejects it ("unsupported external secret"). Use it with `docker stack deploy`.

Cite: [compose reference — services secrets](https://docs.docker.com/reference/compose-file/services/#secrets).

**When NOT to apply.** Genuinely non-secret config (log level, feature
flags, base URLs) — env vars are fine for those. The cost of the
indirection is small enough that "default to files for anything
sensitive" is the right policy.
