---
type: Best-Practice Rule
title: Pure ASGI middleware, not Starlette's `BaseHTTPMiddleware`, for anything that sets a ContextVar (request id)
description: Use pure ASGI middleware, not `BaseHTTPMiddleware`, for anything that sets a ContextVar.
tags: [asyncio, logging]
---

**What.** Middleware that sets a ContextVar — like OBS-004's
`RequestIdMiddleware` — is a plain ASGI class (`__init__(app)`,
`async __call__(scope, receive, send)`) that wraps `send` to add its
header, and passes non-HTTP scopes straight through.

**Why.** Starlette documents that `BaseHTTPMiddleware` stops ContextVar
changes propagating upward, and that one placed early in the stack
disrupts ContextVars for the pure ASGI middleware after it. The request
id lives in a ContextVar, so a `BaseHTTPMiddleware` anywhere in front of
the logging would break correlation. (A commonly repeated claim that
`BaseHTTPMiddleware` buffers and breaks streaming isn't in Starlette
1.7.0's documented limitations, so it isn't the reason recorded here.)
Source: https://github.com/Kludex/starlette/blob/1.7.0/docs/middleware.md

> Using `BaseHTTPMiddleware` will prevent changes to [`contextvars.ContextVar`](https://docs.python.org/3/library/contextvars.html#contextvars.ContextVar)s from propagating upwards.

> Importantly, this also means that if a `BaseHTTPMiddleware` is positioned earlier in the middleware stack, it will disrupt `contextvars` propagation for any subsequent Pure ASGI Middleware that relies on them.

**How.** The shape, stripped to its skeleton (OBS-004 has the full
request-id version):

```python
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class PureAsgiMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # lifespan, websocket: pass straight through
            await self.app(scope, receive, send)
            return

        async def wrapped_send(message: Message) -> None:
            await send(message)  # edit http.response.start headers here

        await self.app(scope, receive, wrapped_send)


app.add_middleware(PureAsgiMiddleware)
```

**When NOT to apply.** For a quick middleware that only reads the
request and touches no ContextVar, `@app.middleware("http")` is shorter
and fine.
