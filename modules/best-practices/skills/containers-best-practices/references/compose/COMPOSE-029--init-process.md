---
type: Best-Practice Rule
title: "Set `init: true` on services whose image has no init process"
description: "Set `init: true` on services whose image runs the app as PID 1 without an init — signals get forwarded and zombies reaped; doesn't replace DOCKER-006 for images you build."
tags: [signals, graceful-shutdown]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:15.162495Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:15.162495Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** When a long-lived service's image runs the app directly as
PID 1 — no `tini`/`dumb-init` `ENTRYPOINT` (DOCKER-006) — set
`init: true` on the service. Compose then runs Docker's init (the same
binary as `docker run --init`) as PID 1, which forwards signals to the
app and reaps zombie processes.

**Why.** A process running as PID 1 gets no default signal handlers: a
`SIGTERM` the app doesn't explicitly handle is ignored, so `docker compose
stop`/`down` waits out the 10-second grace period and then `SIGKILL`s it —
no graceful shutdown, dropped in-flight requests, unflushed buffers. PID 1
also inherits every orphaned child; an app that spawns subprocesses (shell
wrappers, headless browsers, `git`) without reaping them accumulates
zombies until the PID limit is hit. You often can't rebuild a third-party
image to add an init; `init: true` fixes it from the compose file.

**How.**

```yaml
services:
  worker:
    image: ghcr.io/vendor/worker:2.3.1@sha256:...   # runs its binary as PID 1
    init: true
```

Cite: [compose reference — init](https://docs.docker.com/reference/compose-file/container-spec/#init).

**When NOT to apply.** Images that already ship an init as their
`ENTRYPOINT` (DOCKER-006 applied) — a second init adds nothing. It does
not replace DOCKER-006 for images you build: bake the init into the image
so it behaves the same under `docker run`, Kubernetes and Compose.
