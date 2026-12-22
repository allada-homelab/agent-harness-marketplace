---
type: Best-Practice Rule
title: Raise `stop_grace_period` for services that flush on shutdown
description: Raise `stop_grace_period` on databases, queue consumers and workers that flush on SIGTERM; Compose SIGKILLs after 10 s by default.
tags: [graceful-shutdown, signals]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:15.575220Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:15.575220Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** Set `stop_grace_period` on databases, queue consumers and
workers to cover their real shutdown time.

**Why.** Compose waits 10 seconds after `SIGTERM`, then sends
`SIGKILL`. A service still flushing or finishing a job is killed partway
through on every `stop`, `down` and redeploy. Checked on Compose v5.6.0:
a container that ignored `SIGTERM` took 10.3 s to stop and exited 137
(killed); with `stop_grace_period: 3s` it took 3.5 s. The same cut-off
applies to a slow but well-behaved shutdown.

**How.**

```yaml
services:
  postgres:
    image: postgres:18-alpine
    stop_grace_period: 1m        # checkpoint before shutdown
  worker:
    build: .
    init: true                   # signals reach the app (COMPOSE-029)
    stop_grace_period: 2m        # longest job's drain time
```

Cite: [compose reference — stop_grace_period](https://docs.docker.com/reference/compose-file/container-spec/#stop_grace_period).

**When NOT to apply.** Stateless services that exit promptly on `SIGTERM`;
the default is fine. A longer grace period doesn't fix an app that never
handles `SIGTERM` (COMPOSE-029, DOCKER-006); it only delays the kill.
