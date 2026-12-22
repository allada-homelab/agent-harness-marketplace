---
type: Best-Practice Rule
title: "Use `depends_on` with `condition: service_healthy`"
description: "Use `depends_on` with `condition: service_healthy`, not bare `depends_on`; add `restart: true` (≥2.17) to restart on dependency updates and `required: false` (≥2.20) for optional dependencies."
tags: [health-checks, configuration]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:14.471917Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:14.471917Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** When one service needs another to be *ready*, declare:

```yaml
depends_on:
  postgres:
    condition: service_healthy
```

Not the short form:

```yaml
depends_on:
  - postgres
```

**Why.** The short form only waits for the container to *start*, not for the
process inside to be ready. Real failure mode: web service comes up before
Postgres has finished initializing, fails its first connection, exits, and
the container goes into a restart loop. Or worse, the service starts but
hangs on the first query.

For this to work, the depended-on service needs a healthcheck (in the
compose file or its Dockerfile — see DOCKER-007 / COMPOSE-011).

**How.**

```yaml
services:
  postgres:
    image: postgres:16-alpine@sha256:...
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U postgres -d postgres"]
      interval: 5s
      timeout: 3s
      retries: 10
      start_period: 10s

  api:
    build: .
    depends_on:
      postgres:
        condition: service_healthy
```

Pass `-h 127.0.0.1` to `pg_isready`. Without it, it probes the Unix
socket, and on first boot the official image runs a temporary setup
server that listens on the socket only (`listen_addresses=''` in its
`docker-entrypoint.sh`). The check can then pass before the real server
accepts TCP connections from `api`.

Available conditions: `service_started` (default short-form behavior),
`service_healthy` (preferred), `service_completed_successfully` (for one-shot
init containers).

Two more long-syntax keys:

- `restart: true` (Compose ≥2.17) — Compose restarts this service after it
  updates the dependency (e.g. the API restarts when `postgres` is recreated),
  so a stale connection pool does not outlive its database.
- `required: false` (Compose ≥2.20) — Compose only warns when the dependency
  isn't started or available, instead of failing; use it for a dependency that
  lives in an optional profile (COMPOSE-004).

```yaml
    depends_on:
      postgres:
        condition: service_healthy
        restart: true
      otel-collector:
        condition: service_started
        required: false
```

Cite: [compose reference — depends_on](https://docs.docker.com/reference/compose-file/workload-spec/#depends_on).

**When NOT to apply.** When the service can genuinely tolerate the
dependency being unavailable (and has retry/backoff). Even then, the
healthcheck-aware form makes startup faster and more predictable.
