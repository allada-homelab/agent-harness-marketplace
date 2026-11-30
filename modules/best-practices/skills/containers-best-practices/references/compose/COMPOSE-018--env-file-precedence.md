---
type: Best-Practice Rule
title: Know the `--env-file` and `.env` precedence
description: "Know the two unrelated `.env` mechanisms: project-dir `.env` (parse-time `${VAR}` substitution) vs `env_file:` (runtime container env). Shell variables win; `--env-file` replaces the project `.env` rather than layering over it; inspect with `docker compose config`."
tags: [environment-variables, configuration]
x-bp-when: compose
---

**What.** Compose has *two* unrelated `.env` mechanisms, and confusing
them is a common source of "why isn't my variable picked up" debugging:

1. **`.env` in the project directory** — substituted into the compose file at *parse time* (`${VAR}` in compose.yml). Auto-loaded.
2. **`env_file:` in a service** — read by the *container* at runtime, into the service's environment. Not used for compose-file substitution.

`--env-file FILE` (on the `docker compose` command line) *replaces* the
project `.env` for mechanism #1. When it is set, the project `.env` is not
loaded at all.

**Why.** Three real footguns:

1. **`.env` is parse-time, not runtime.** If a value is in `.env` but not referenced as `${VAR}` in compose.yml and not in any `env_file:`, the container won't see it. People expect `.env` to "just be there" inside containers.
2. **`--env-file` doesn't help containers.** It only changes the file used for compose-file substitution. Pass `env_file:` on the service to get values into the container.
3. **Variable precedence** is not what most people guess. Highest to lowest:
   1. Variables set in the shell (`export FOO=bar; docker compose up`).
   2. The file given by `--env-file`.
   3. Only when `--env-file` is not set: the `.env` file in the project directory.

   So `--env-file` doesn't layer over `.env`; it replaces it. Checked
   on Compose v5.6.0: with `.env` setting `A` and `B` and `ci.env` setting
   only `B`, `--env-file ci.env` resolved `A` as unset and `B` from
   `ci.env`. A stale `export`ed shell variable beats both files silently.

**How.** Make the layering explicit:

```yaml
# compose.yml
services:
  api:
    build: .
    # env_file: containers see these as env vars
    env_file:
      - .env.shared      # committed, defaults
      - .env             # gitignored, local overrides
    # environment: per-service overrides on top of env_file
    environment:
      LOG_LEVEL: ${LOG_LEVEL:-info}    # parse-time substitution from .env
```

For different environments, separate files and load explicitly:

```bash
# Local dev
docker compose up

# Staging — compose-file substitution from .env.staging
docker compose --env-file .env.staging up

# Production — set vars in shell (CI), don't ship .env
LOG_LEVEL=warn DATABASE_URL=... docker compose up
```

To see what Compose actually resolved, run `docker compose config` (the
interpolated model) or `docker compose config --environment`, which lists
the variables available for interpolation. That list includes the whole
shell environment, so keep it out of CI logs and tickets: it can expose
secrets.

Cite: [compose env-file docs](https://docs.docker.com/compose/how-tos/environment-variables/set-environment-variables/),
[variable interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/).

**Two-file convention that works:**

- `.env.example` — committed. Documents every variable the stack needs (`DATABASE_URL=postgres://user:pass@db:5432/app`). Copied on first clone.
- `.env` — gitignored. Real values for local dev. Created from `.env.example`.

**When NOT to apply.** Single-environment setups where one `.env` file
serves all uses — there's nothing to disambiguate. Even then, naming
files explicitly (`.env.example`) helps onboarding.
