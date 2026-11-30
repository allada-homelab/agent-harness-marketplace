---
type: Best-Practice Rule
title: Avoid `VOLUME` instructions in application Dockerfiles
description: Avoid `VOLUME` instructions in application Dockerfiles (leaks orphaned anonymous volumes on `docker run` without `-v` and punches writable holes through `--read-only`); declare volumes in Compose/Kubernetes instead.
tags: [volumes, filesystem]
x-bp-when: dockerfile
---

**What.** Do not declare `VOLUME ["/app/data"]` inside application Dockerfiles;
declare persistent volumes at deploy time in `compose.yml` (COMPOSE-002) or
Kubernetes manifests instead.

**Why.** Every `docker run` or CI test run against an image with a Dockerfile
`VOLUME` that omits an explicit `-v` mount silently creates an **orphaned
anonymous volume** on the host disk that persists after container exit unless
`--rm` is passed. It also couples runtime storage policy to the image build and
unexpectedly punches a writable hole through a `--read-only` root filesystem
(SEC-031). *(Note: the older folklore that subsequent `RUN` writes under a
`VOLUME` are discarded applies to the deprecated legacy builder; BuildKit
preserves them.)*

Cite: [Dockerfile reference — VOLUME](https://docs.docker.com/reference/dockerfile/#volume).

**How.**

```dockerfile
# bad — leaks orphaned anonymous volumes on every `docker run` without `-v`
VOLUME ["/app/data"]

# good — create the directory with non-root ownership; mount volumes in compose.yml / Kubernetes
RUN mkdir -p /app/data && chown 10001:10001 /app/data
```

**When NOT to apply.** Official stateful database base images (e.g., Postgres,
Redis) that intentionally mandate an anonymous volume fallback so users never
accidentally write database files into the slow overlayfs writable layer.
