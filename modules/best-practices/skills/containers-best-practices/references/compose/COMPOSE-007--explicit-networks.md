---
type: Best-Practice Rule
title: Define explicit networks for multi-service apps
description: Define explicit `networks` for multi-service apps; don't rely on the default bridge for everything.
tags: [network]
x-bp-when: compose
---

**What.** Define named networks and assign services to them, rather than
relying entirely on the default bridge network.

**Why.** Explicit networks let you isolate service-to-service traffic
(e.g. `api` and `db` on a backend network, `nginx` and `api` on a frontend
network — `nginx` can't reach the DB directly). They also document
intended communication paths.

A named network only separates services from *each other*. Each one is
still an ordinary bridge with outbound internet access. To cut a backend
off from the outside, mark it `internal: true`
([compose networks — internal](https://docs.docker.com/reference/compose-file/networks/#internal)).
A service attached *only* to an internal network also loses its
published `ports:`. They bind, but the host can't reach them. So publish
ports only from services that also sit on a non-internal network.

**How.**

```yaml
services:
  nginx:
    image: nginx:1.27-alpine
    networks: [frontend]

  api:
    build: .
    networks: [frontend, backend]
    depends_on:
      postgres:
        condition: service_healthy

  postgres:
    image: postgres:16-alpine
    networks: [backend]   # not reachable from nginx, no internet egress

networks:
  frontend:
  backend:
    internal: true
```

For simple two-service apps, the default network is fine — don't add
complexity until it earns its keep.

**When NOT to apply.** Single-service or trivial two-service compose files.
Explicit networking is worth the cost once you have ≥3 services or any
sensitive service that shouldn't be broadly reachable.
