---
type: Best-Practice Rule
title: "Enforce WebSocket hygiene: authenticate before `accept()`, handle `WebSocketDisconnect`, and don't rely on HTTP middleware"
description: Authenticate WebSockets and validate `Origin` before `accept()`, handle `WebSocketDisconnect` cleanly, and don't rely on HTTP middleware.
tags: [auth, network]
x-bp-when: websockets
---

**What.** On `@router.websocket(...)` endpoints: validate `Origin` and
authenticate the caller **before** calling `await ws.accept()` (closing
with `status.WS_1008_POLICY_VIOLATION` on failure), handle
`WebSocketDisconnect` cleanly in a `try/finally` that unregisters the
connection, enforce message size/rate bounds, and remember that
HTTP-only middleware does not run on WebSockets.

**Why.** Three WebSocket-specific traps in Starlette/FastAPI:

1. **HTTP middleware is bypassed.** Pure ASGI middleware that guards
   `if scope["type"] != "http":` (OBS-004, OBS-006) and Starlette's
   `CORSMiddleware` do not enforce origin checks on WebSocket upgrades.
   Without an explicit `Origin` check on cookie-authenticated
   WebSockets, any third-party webpage can open an authenticated socket
   (Cross-Site WebSocket Hijacking).
2. **Accepting before auth wastes resources.** Calling `await ws.accept()`
   before validating credentials completes the upgrade handshake for
   unauthenticated attackers.
3. **Uncaught `WebSocketDisconnect` leaks connections.** Normal client
   disconnects raise `WebSocketDisconnect`; letting it bubble skips
   in-memory hub/registry cleanup and floods logs with tracebacks.

**How.**

```python
from fastapi import WebSocket, WebSocketDisconnect, status


@router.websocket("/ws/events")
async def events_ws(ws: WebSocket) -> None:
    origin = ws.headers.get("origin")
    if origin not in ws.app.state.settings.allowed_ws_origins:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user = await authenticate_ws(ws)  # cookie or short-lived one-time ticket, not long-lived JWT in query
    if user is None:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await ws.accept()
    hub = ws.app.state.ws_hub
    hub.register(user.id, ws)
    try:
        while True:
            data = await ws.receive_text()
            if len(data) > 16_384:
                await ws.close(code=status.WS_1009_MESSAGE_TOO_BIG)
                return
            await hub.handle(user.id, data)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(user.id, ws)
```

Avoid passing long-lived bearer JWTs in query strings (`?token=...`),
which end up in proxy access logs and browser history; prefer
`HttpOnly` session cookies (paired with the `Origin` check above) or a
short-lived, single-use ticket minted over an authenticated HTTPS
`POST`.

**When NOT to apply.** Services that only need server-to-client push —
use Server-Sent Events (`StreamingResponse` with
`media_type="text/event-stream"`) instead of WebSockets, which works
over standard HTTP middleware and proxies.
