---
type: Best-Practice Rule
title: Put container labels under `labels:`, not `deploy.labels`
description: Put container labels (Traefik, autoheal, discovery) under the service's `labels:`; `deploy.labels` never reach containers under plain Compose.
tags: [configuration]
x-bp-when: compose
---

**What.** Labels that a tool reads from containers (Traefik routing,
autoheal, monitoring discovery) go under the service's `labels:`.

**Why.** `deploy.labels` "are only set on the service and not on any
containers for the service". Under plain Compose there is no service
object for them to land on, so Traefik never sees a router defined there
and nothing reports an error. Checked on Compose v5.6.0: a container
carried the `labels:` entry `com.example.svc` but not the
`deploy.labels` entry `com.example.dep`.

**How.**

```yaml
services:
  api:
    labels:
      traefik.enable: "true"
      traefik.http.routers.api.rule: "Host(`api.example.com`)"
```

Cite: [compose deploy — labels](https://docs.docker.com/reference/compose-file/deploy/#labels),
[compose reference — labels](https://docs.docker.com/reference/compose-file/services/#labels).

**When NOT to apply.** Swarm stacks where the tool reads *service*
labels (Traefik's Swarm provider); those belong in `deploy.labels`.
