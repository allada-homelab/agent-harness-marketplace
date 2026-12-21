---
type: Best-Practice Rule
title: Publish only the ports the host needs, bound to `127.0.0.1` unless exposure is intended
description: Publish only ports the host needs; an unqualified `ports:` mapping binds 0.0.0.0 and bypasses the host firewall — bind dev-only ports to `127.0.0.1:HOST:CONTAINER` and don't publish backing services at all.
tags: [network, least-privilege]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:15.428062Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:15.428062Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** Don't publish database, cache or queue ports: other services
reach them over the project network without `ports:` (COMPOSE-036).
Publish dev-only ports as `127.0.0.1:HOST:CONTAINER`. Use an unqualified
mapping only for a service meant to be reachable from other machines.

**Why.** "If you do not specify a host IP (such as `127.0.0.1`), Docker
binds to all interfaces (`0.0.0.0`), bypassing host firewall rules."
Checked: `ports: ["18081:8080"]` bound `0.0.0.0:18081`, while
`"127.0.0.1:18082:8081"` bound `127.0.0.1:18082`. On a laptop on shared
Wi-Fi or a VPS with a public IP, an unqualified Postgres or Redis
mapping is reachable from the network, and ufw-style rules don't stop
it.

**How.**

```yaml
services:
  web:
    ports: ["443:8443"]               # public on purpose
  postgres:
    image: postgres:18-alpine
    expose: ["5432"]                  # documentation only; nothing published
  redis:
    image: redis:7-alpine
    ports: ["127.0.0.1:6379:6379"]    # dev access from the host only
```

The same applies to `docker run -p` in scripts.

Cite: [compose reference — ports](https://docs.docker.com/reference/compose-file/workload-spec/#ports),
[compose reference — expose](https://docs.docker.com/reference/compose-file/workload-spec/#expose).

**When NOT to apply.** Services whose job is to accept outside traffic:
the reverse proxy, a public API.
