---
type: Best-Practice Rule
title: Add `HEALTHCHECK` for long-lived services
description: Add `HEALTHCHECK` for long-lived services.
tags: [health-checks]
x-bp-when: dockerfile
---

**What.** Declare a `HEALTHCHECK` instruction so the container can self-report
liveness/readiness. Orchestrators use this to decide when to restart, route
traffic, or move on with `depends_on: condition: service_healthy` (see
COMPOSE-001).

**Why.** Without a healthcheck, "container is running" means "the process
exists" — not "the process is serving requests." A web server can deadlock,
a DB connection pool can starve, and `docker ps` will still report `Up`.

**How.**

```dockerfile
# exec form, no curl needed: slim and distroless images don't ship curl
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
```

The container `HEALTHCHECK` is a *liveness* check: can this process serve
a request at all? Don't make it check the database or other dependent
services. A DB blip then marks every replica unhealthy at once, and
restarts pile onto the outage. Kubernetes' probe docs warn that
"Incorrect implementation of liveness probes can lead to cascading
failures"
([Liveness, Readiness and Startup Probes](https://kubernetes.io/docs/concepts/workloads/pods/probes/)).
Put dependency checks on a separate readiness endpoint instead
([OBS-001](../../../fastapi-best-practices/references/observability/OBS-001--liveness-readiness-probes.md)).
Set `--start-period` to skip the boot window where transient failures are
expected.

One-shot jobs that reuse the service image (migrations, CLIs) inherit its
`HEALTHCHECK`. In compose, turn it off for them with
`healthcheck: { disable: true }`.

In Kubernetes, prefer pod-level `livenessProbe`/`readinessProbe` and skip
the Dockerfile `HEALTHCHECK` (Kubernetes ignores it). For docker-compose and
plain `docker run`, the Dockerfile-level healthcheck is what's used.

**When NOT to apply.** Short-lived batch containers (CLI tools, cron jobs).
For jobs, exit-code semantics are what matters, not liveness.
