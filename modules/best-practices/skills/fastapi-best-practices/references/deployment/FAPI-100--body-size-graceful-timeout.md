---
type: Best-Practice Rule
title: Enforce request body size limits and an explicit `--timeout-graceful-shutdown` on Uvicorn
description: Enforce request body size limits (proxy + ASGI middleware) and set `--timeout-graceful-shutdown` on Uvicorn below the container stop grace period.
tags: [graceful-shutdown, resource-limits, timeouts]
x-bp-when: deploy
---

**What.** Cap HTTP request body sizes both at the reverse proxy and in
a pure-ASGI middleware (returning `413 Content Too Large` for both
`Content-Length` headers and chunked streams), and pass
`--timeout-graceful-shutdown` (e.g. `25` seconds) to Uvicorn set strictly
below the orchestrator's `terminationGracePeriodSeconds` or Compose
`stop_grace_period`
([COMPOSE-042](../../../containers-best-practices/references/compose/COMPOSE-042--stop-grace-period.md)).

**Why.** Two production resilience defaults are missing out of the box:

1. **No request body limit.** Neither Uvicorn nor FastAPI caps request
   body size by default. A single client posting a 500 MB JSON body (or
   chunked stream without `Content-Length`) can OOM-kill the worker
   before route validation ever runs.
2. **Unbounded graceful shutdown wait.** Without
   `--timeout-graceful-shutdown`, Uvicorn waits indefinitely for
   long-lived or slow connections after `SIGTERM` until Kubernetes or
   Docker sends `SIGKILL` — aborting in-flight requests and skipping
   `lifespan` `finally:` cleanup (DB pool disposal and OTel span flush,
   FAPI-004, OBS-003). Setting `--timeout-graceful-shutdown` a few
   seconds below `stop_grace_period` guarantees `lifespan` teardown runs
   before `SIGKILL`.

**How.**

```bash
# Leave ~5s headroom for lifespan shutdown (DB pool dispose + OTel flush)
# inside a 30s Kubernetes terminationGracePeriodSeconds / Compose stop_grace_period.
uvicorn app.main:create_app --factory \
  --host 0.0.0.0 --port 8000 \
  --timeout-graceful-shutdown 25
```

```python
from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class MaxBodySizeMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int = 1_048_576) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_length = Headers(scope=scope).get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > self.max_bytes:
            resp = JSONResponse(
                {"type": "about:blank", "title": "Content Too Large", "status": 413, "detail": "Request body exceeds limit."},
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                media_type="application/problem+json",
            )
            await resp(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    # FastAPI turns any other exception raised while reading the body
                    # into a 400; an HTTPException passes through to the app's
                    # handler (FAPI-050) as a 413.
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail="Request body exceeds limit.",
                    )
            return message

        await self.app(scope, limited_receive, send)
```

Also enforce matching body caps at the edge proxy (e.g. nginx
`client_max_body_size`) and ensure PID 1 forwards `SIGTERM` cleanly
([DOCKER-006](../../../containers-best-practices/references/dockerfile/DOCKER-006--pid1-init.md)).

**When NOT to apply.** Dedicated large-file upload routes should exempt
themselves from the small JSON body cap and enforce streaming chunk
limits per FAPI-101 instead. Always keep `--timeout-graceful-shutdown`
configured in production.
