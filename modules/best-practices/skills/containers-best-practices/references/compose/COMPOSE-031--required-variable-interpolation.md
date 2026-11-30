---
type: Best-Practice Rule
title: Mark required interpolated variables with `${VAR:?message}`
description: Mark required interpolated variables `${VAR:?message}` and optional ones `${VAR:-default}`; a bare unset `${VAR}` becomes an empty string with only a warning (`postgres:${V}` → `postgres:`).
tags: [environment-variables, configuration]
x-bp-when: compose
---

**What.** In compose files, write `${VAR:?message}` for every value the
stack can't run without (image tags, ports, volume sources, `include`
paths), and `${VAR:-default}` for optional ones. Don't write a bare
`${VAR}`.

**Why.** An unset variable becomes an empty string with only a warning.
Checked on Compose v5.6.0: `image: "postgres:${PGV}"` with `PGV` unset
printed `The "PGV" variable is not set. Defaulting to a blank string.`,
resolved to `postgres:`, and exited 0. With `${PGV:?set PGV}` it failed
with `required variable PGV is missing a value: set PGV` (rc=1), also
when `PGV` was set but empty, because the colon forms treat empty as
missing. A bare `- DEBUG` entry in `environment:` (no `=` and no `${}`)
forwards the shell's value and gives no warning at all when it is unset.

**How.**

```yaml
include:
  - ${INFRA_PATH:?set INFRA_PATH to the infra checkout}/compose.yaml

services:
  api:
    image: "ghcr.io/myorg/api:${API_TAG:?set API_TAG}"
    ports:
      - "127.0.0.1:${API_PORT:-8000}:8000"
```

`docker compose config --quiet` in CI (COMPOSE-030) turns a missing
required variable into a failed job instead of a broken deploy.

Cite: [compose reference — interpolation](https://docs.docker.com/reference/compose-file/interpolation/),
[variable interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/).

**When NOT to apply.** When an empty value is valid and intended, use
the colon-less forms: `${VAR-default}` falls back only when `VAR` is
unset, and `${VAR?message}` fails only when it is unset.
