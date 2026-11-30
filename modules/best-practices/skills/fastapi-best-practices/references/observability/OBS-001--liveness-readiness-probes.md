---
type: Best-Practice Rule
title: "`/healthz` is liveness (no dependency checks); `/readyz` is readiness (checks the database, 503 problem+json when it can't)"
description: "`/healthz` is liveness (no dependency checks); `/readyz` is readiness (checks the database, 503 problem+json)."
tags: [health-checks, kubernetes]
---

**What.** Serve two unauthenticated probes. `/healthz` returns 200
`{"status": "ok"}` and touches nothing. `/readyz` runs `SELECT 1` through
the pool with a 2 s timeout, and returns 200 `{"status": "ready"}` or a
503 problem+json naming the failure (`database unavailable:
<ExceptionType>`). The image's `HEALTHCHECK` probes `/healthz`.

**Why.** An orchestrator restarts a container that fails liveness and
stops routing traffic to one that fails readiness. If liveness checked
the database, an outage would restart every replica. That fixes nothing
and adds reconnect load just as the database recovers, a cascading
failure. Readiness checking the database takes out of rotation a replica
that could only return errors, and it comes back without a restart once
the database answers.
Source: https://kubernetes.io/docs/concepts/workloads/pods/probes/

> When your app has a strict dependency on back-end services, you can implement both a liveness and a readiness probe. The liveness probe passes when the app itself is healthy, but the readiness probe additionally checks that each required back-end service is available.

> Incorrect implementation of liveness probes can lead to cascading failures.

**How.**

```python
import asyncio

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}  # liveness: never touches a dependency


@router.get("/readyz", responses={503: {"description": "Not ready"}})
async def readyz(request: Request) -> JSONResponse:
    try:
        async with asyncio.timeout(2), request.app.state.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:  # any failure means "not ready", not a 500
        return JSONResponse(
            {
                "type": "about:blank",
                "title": "Service Unavailable",
                "status": 503,
                "detail": f"database unavailable: {type(exc).__name__}",
            },
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            media_type="application/problem+json",
        )
    return JSONResponse({"status": "ready"})
```

```dockerfile
# Liveness only; the image's own Python, no curl (DOCKER-007).
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
```

For container and Compose healthcheck patterns (wait-on dependencies and
local-only proxy health endpoints), see
[DOCKER-007](../../../containers-best-practices/references/dockerfile/DOCKER-007--healthcheck-instruction.md),
[COMPOSE-011](../../../containers-best-practices/references/compose/COMPOSE-011--healthcheck-placement.md),
and [COMPOSE-014](../../../containers-best-practices/references/compose/COMPOSE-014--proxy-local-healthcheck.md).

**When NOT to apply.** Docker and Compose have a single healthcheck and
don't route by readiness, so there `/readyz` is informational (point the
Compose healthcheck at `/healthz`). Readiness only pays off behind a load
balancer or Kubernetes Service that honours it. At high probe rates,
every `/readyz` call is a database round trip, so keep the probe interval
sensible.
