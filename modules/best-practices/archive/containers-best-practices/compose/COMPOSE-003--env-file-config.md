---
type: Best-Practice Rule
title: Use `env_file` for non-secret, per-environment config
description: "Use `env_file` for non-secret, per-environment config (credentials go to secrets, SEC-009); `environment:` beats `env_file` even when empty, later env files win, and optional files need `required: false`."
tags: [environment-variables, configuration]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:14.746691Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:14.746691Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** Put non-secret configuration that changes between environments
(log level, feature flags, hostnames) in a file referenced by
`env_file:` rather than inline in `environment:`. Passwords, tokens and
keys go in neither: pass them as Compose secrets (SEC-009).

**Why.** Docker's guidance is explicit: "Don't use environment variables
to pass sensitive information, such as passwords, in to your containers.
Use secrets instead." Moving a credential into an `env_file` still hands
it to the container as an environment variable. For non-secret values,
`env_file` separates *what the service needs* from *what the value is*
in each environment.

Three precedence rules decide which value wins, and each can silently
give the wrong one:

1. `environment:` overrides `env_file` for the same name, "even if those
   values are empty or undefined". A leftover `X: ""` in compose.yaml
   masks the file's `X=fromfile` (checked on Compose v5.6.0).
2. An `env_file` list is read top-down, and a later file overrides an
   earlier one.
3. The image's Dockerfile `ENV` has the lowest precedence; any
   `environment:` or `env_file` entry replaces it.

A listed file that doesn't exist is an error (`env file .../missing.env
not found`, rc=1), so a developer-local file needs `required: false`.

**How.**

```yaml
services:
  api:
    build: .
    env_file:
      - .env.shared               # committed, non-secret defaults
      - path: ./.env.local        # gitignored, per-developer overrides
        required: false           # skipped when missing instead of failing
    secrets:
      - db_password               # credentials go through SEC-009, not env_file

secrets:
  db_password:
    file: ./secrets/db_password.txt
```

```
# .env.shared (committed)
LOG_LEVEL=info
FEATURE_NEW_CHECKOUT=false
DB_HOST=postgres
```

Cite: [Set environment variables](https://docs.docker.com/compose/how-tos/environment-variables/set-environment-variables/),
[environment variable precedence](https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence/),
[compose reference — env_file](https://docs.docker.com/reference/compose-file/container-spec/#env_file).

**When NOT to apply.** A single stable, non-secret value can stay inline
in `environment:`; it reads better than a separate file. An image that
reads a credential only from an environment variable (no `_FILE`
variant) is a documented exception to SEC-009. It is not a reason to
put the value in a committed file.
