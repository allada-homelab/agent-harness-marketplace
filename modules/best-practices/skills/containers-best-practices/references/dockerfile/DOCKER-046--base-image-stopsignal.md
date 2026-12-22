---
type: Best-Practice Rule
title: Verify the base image's `STOPSIGNAL` and set it explicitly when installing a non-SIGTERM daemon yourself
description: Check the base image's `StopSignal` first (`docker image inspect`), and set `STOPSIGNAL` explicitly when installing a non-SIGTERM daemon yourself (e.g., Nginx on plain Debian/Alpine needs `STOPSIGNAL SIGQUIT`; official Nginx images already set it).
tags: [signals, graceful-shutdown]
x-bp-when: dockerfile
generated: {by: "process:rules-sweep", at: "2026-12-21T14:53:58.983725Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:53:58.983725Z", x-bp-against: "nginx-unprivileged@2c14cd91735f; Docker Engine 29.9.0"}
---

**What.** Check the base image's configured stop signal
(`docker image inspect --format '{{.Config.StopSignal}}' <image>`) before
adding `STOPSIGNAL`. Official images like `nginx/nginx-unprivileged` (the old `nginxinc/` name is frozen, see NODE-006) already
set `StopSignal: SIGQUIT`. Observed on Docker Engine 29.9.0: `nginx/nginx-unprivileged:stable-alpine` reports `SIGQUIT` and user `101`. Declare `STOPSIGNAL` explicitly when you install a
non-`SIGTERM` daemon (such as Nginx on a plain Debian/Alpine base, or Apache
`SIGWINCH`) or replace the base image's runtime with a process that expects a
different graceful-shutdown signal.

**Why.** `docker stop` and Kubernetes send `SIGTERM` by default. For Nginx
installed on a plain OS base, `SIGTERM` triggers a **fast shutdown** that drops
active client connections immediately, whereas `SIGQUIT` drains workers
gracefully. Conversely, adding a blind `STOPSIGNAL` when the base already sets
it is redundant — check first so audits don't produce false positives.

**How.**

```dockerfile
# Plain Alpine/Debian base where you install nginx yourself — base StopSignal is SIGTERM
FROM alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2
RUN apk add --no-cache nginx
STOPSIGNAL SIGQUIT
```

Cite: [Dockerfile reference — STOPSIGNAL](https://docs.docker.com/reference/dockerfile/#stopsignal).

**When NOT to apply.** Services that already handle `SIGTERM` gracefully (Go,
Node, Python/uvicorn, Rust, `tini`), or official daemon base images that
already set the right `StopSignal` (verify with `docker image inspect`).
