---
type: Best-Practice Rule
title: Use a self-contained `--healthcheck` binary flag on distroless/scratch Rust services
description: Use a self-contained `--healthcheck` binary flag on distroless/scratch Rust services instead of installing `curl` or a shell.
tags: [health-checks, image-size]
x-bp-when: rust
---

**What.** Expose a lightweight subcommand or flag (e.g., `app --healthcheck`)
that hits the local `/healthz` endpoint and exits 0/1, rather than installing
`curl` or using a shell-based `HEALTHCHECK`.

**Why.** `gcr.io/distroless/cc-debian13:nonroot` and `scratch` ship no shell,
`curl`, or `wget`. A shell-form `HEALTHCHECK` or `CMD ["curl", ...]` fails on
every check and keeps the container permanently `unhealthy` (DOCKER-007).

**How.**

```dockerfile
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["/usr/local/bin/app", "--healthcheck"]
```

**When NOT to apply.** Kubernetes deployments using pod-level `httpGet`
liveness/readiness probes (Kubernetes ignores Dockerfile `HEALTHCHECK`), or
short-lived CLI/batch containers.
