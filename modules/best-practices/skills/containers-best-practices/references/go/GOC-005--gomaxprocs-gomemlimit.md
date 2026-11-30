---
type: Best-Practice Rule
title: Rely on Go 1.25+ container-aware `GOMAXPROCS` and set `GOMEMLIMIT` at deploy time
description: On Go ≥ 1.25, rely on native container-aware `GOMAXPROCS` (do not hardcode `ENV GOMAXPROCS`; drop `automaxprocs`) and set `GOMEMLIMIT` at deploy time (~70–80% of container memory limit).
tags: [resource-limits, performance, memory]
x-bp-when: go
x-bp-requires: go>=1.25
---

**What.** On Go ≥ 1.25, do **not** hardcode `ENV GOMAXPROCS` in Dockerfiles
and remove `go.uber.org/automaxprocs`. Pair container memory limits with
`GOMEMLIMIT` configured at **deploy time** (Compose/Kubernetes, ~70–80% of the
container's memory limit), not baked into the Dockerfile.

**Why.** Go 1.25 reads Linux cgroup v1/v2 CPU quotas natively at startup and
re-checks them dynamically (supporting in-place vertical pod scaling). Setting
a static `GOMAXPROCS` env var permanently disables dynamic tracking. Conversely,
Go does **not** auto-derive `GOMEMLIMIT` from cgroups: without it, the GC sizes
heap growth against host RAM and can trigger sudden kernel `OOMKilled` crashes.

**How.**

```yaml
# compose.yml / Kubernetes manifest (deploy time, not Dockerfile)
services:
  api:
    image: ghcr.io/org/api@sha256:...
    deploy:
      resources:
        limits:
          cpus: "2.0"
          memory: 512M
    environment:
      # GOMAXPROCS intentionally omitted — Go 1.25+ tracks cgroups dynamically
      GOMEMLIMIT: 400MiB
```

Cite: [Go 1.25 release notes — Container-aware GOMAXPROCS](https://go.dev/doc/go1.25).

**When NOT to apply.** Codebases stuck on Go < 1.25 still need `automaxprocs`
or deploy-time `GOMAXPROCS` until upgraded.
