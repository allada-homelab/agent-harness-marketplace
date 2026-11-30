---
type: Best-Practice Rule
title: Run one Uvicorn process per container; let the orchestrator replicate
description: Run one Uvicorn process per container (directly from `.venv/bin`, never `uv run` as PID 1); let the orchestrator replicate.
tags: [kubernetes, concurrency, resource-limits]
x-bp-when: deploy
---

**What.** In Kubernetes or any container orchestrator, start the app with
a single process:
`uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000` (or
`fastapi run app/main.py --host 0.0.0.0 --port 8000`). Put `.venv/bin` on
`PATH` and invoke `uvicorn` directly — never wrap production PID 1 in
`uv run` ([UV-013](../../../containers-best-practices/references/uv-python/UV-013--uv-run-pid1.md)) —
and run behind `tini` / `--init` for clean PID 1 signal handling
([DOCKER-006](../../../containers-best-practices/references/dockerfile/DOCKER-006--pid1-init.md)).
Prefer one process per container and avoid `--workers N` or Gunicorn
inside it; scale by running more pods.

**Why.** Multiple workers inside one container blur per-pod metrics (each
worker has its own memory, so the orchestrator's autoscaling signal is
muddied), complicate graceful rolling updates (the container must drain
every worker before replacement), and break one-to-one correlation of pod
logs with request traces. Pod replication is the orchestrator's job and
the right scaling primitive.

**How.**

```dockerfile
# Put .venv/bin on PATH (UV-013) and run under tini (DOCKER-006);
# set explicit graceful-shutdown timeout below stop_grace_period (FAPI-100).
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "25"]
```

```yaml
# k8s Deployment
spec:
  replicas: 4
```

**When NOT to apply.** A single VM or bare-metal host with no
orchestrator is the classic place for multiple workers — there
`uvicorn --workers N` (or Gunicorn managing Uvicorn workers) is the right
way to use all cores.
