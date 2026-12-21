---
type: Best-Practice Rule
title: Use the compose `secrets:` block, not environment variables
description: Use Compose's `secrets:` block (mounted as files under `/run/secrets/`) instead of `environment:` for any sensitive value — env vars leak via `docker inspect`, `/proc/<pid>/environ`, and logs. `file:` secrets are bind mounts that keep the host file's own mode and owner; `uid`/`gid`/`mode` are ignored for them (with a Compose warning).
tags: [secrets, configuration]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:09:25.240322Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:38.434074Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0; buildx v0.38.0; Compose v5.6.0"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:09:25.240322Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0; buildx v0.38.0; Compose v5.6.0"}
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
file, so the container sees the host file's own mode and owner. The `0444`
default applies only where `mode` is honored, i.e. `environment:` sources.
Compose ignores `uid`, `gid` and `mode` for `file:` sources, printing only
a warning. Observed on Docker Compose v5.6.0 / Engine 29.9.0 with a host
file at `600 1002:1002` and a secret requesting uid/gid `103`, mode `0440`:
`docker compose config` printed `secrets.s.uid: uid is not supported outside
Swarm mode and will be ignored` (likewise gid and mode), and inside the
container `stat` showed `600 1002:1002`. (The Compose reference at the pinned
commit still calls these keys "silently ignored"; the observation wins.) Treat the secret as readable by
any process running as the file's owner, and keep the host file itself
`0600`/`0400`. A non-root service user can then read it only if its uid
owns the host file (or the host file's mode allows it); otherwise use an
`environment:` source with `uid`/`mode`.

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
- `file: ./path` — read from a host file; bind-mounted with the host file's mode and owner, `uid`/`gid`/`mode` ignored with a Compose warning.
- `external: true` — reference a secret managed outside compose. Swarm only: plain `docker compose up` without Swarm rejects it ("unsupported external secret"). Use it with `docker stack deploy`.

Cite: [compose reference — services secrets](https://docs.docker.com/reference/compose-file/services/#secrets).

**When NOT to apply.** Genuinely non-secret config (log level, feature
flags, base URLs) — env vars are fine for those. The cost of the
indirection is small enough that "default to files for anything
sensitive" is the right policy.
