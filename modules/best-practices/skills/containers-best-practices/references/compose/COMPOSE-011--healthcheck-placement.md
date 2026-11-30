---
type: Best-Practice Rule
title: Healthchecks belong on the services that need to be waited on
description: Healthchecks belong on the services that need to be waited on, not the waiters.
tags: [health-checks]
x-bp-when: compose
---

**What.** If service A `depends_on: B (condition: service_healthy)`, then
B must define a healthcheck (either in its Dockerfile or in the compose
file). Don't put a healthcheck on A and expect it to influence B.

**Why.** The dependency direction matters. The whole point of healthchecks
in compose is to gate startup ordering. Putting a healthcheck on the
*depending* service does nothing for ordering — though it can still be
useful for orchestrator restart logic.

**How.**

```yaml
services:
  postgres:
    image: postgres:16-alpine
    healthcheck:                          # ← healthcheck on the dependency
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U postgres -d postgres"]
      interval: 5s
      retries: 10

  api:
    build: .
    depends_on:
      postgres:
        condition: service_healthy        # ← waiter references it
```

Common pitfall: relying on `HEALTHCHECK` from a third-party image without
checking what it actually does. Postgres's official image, for example,
ships *without* a healthcheck — you need to add one in compose.

**When NOT to apply.** When the waiter has its own robust retry/backoff
and doesn't need startup gating. Even then, healthchecks give better
visibility (`docker compose ps` shows healthy/unhealthy state).
