---
type: Best-Practice Rule
title: Register a catch-all `Exception` handler for a uniform `500` body; don't log in it
description: Register a catch-all `Exception` handler returning a uniform `500` `problem+json` body (reading `request.state.request_id`); don't log in it (the server already does).
tags: [error-handling, logging]
---

**What.** Install `@app.exception_handler(Exception)` that returns a
`500` in the same RFC 9457 `application/problem+json` shape as your
other error handlers (FAPI-050, FAPI-051, API-003). Don't log the
exception in it, and read the request correlation ID from
`request.state`, not from a ContextVar.

**Why.** Starlette routes this handler to its outermost
`ServerErrorMiddleware`, which shapes what the handler can and can't do
(`starlette/middleware/errors.py`):

- **The exception is already logged.** After sending the handler's
  response, the middleware re-raises: "We always continue to raise the
  exception. This allows servers to log the error". Uvicorn then logs the
  traceback, so a `logger.exception` in the handler logs every error
  twice.
- **It buys a uniform body, not safety.** Without a handler, the
  non-debug default is already a bare `PlainTextResponse("Internal Server
  Error", status_code=500)` with no traceback. The handler's value is
  a body clients can parse like every other error.
- **`debug=True` bypasses it.** With debug on, the middleware renders the
  traceback response before it ever consults the handler, so the handler
  does not protect against a debug flag that ships to production. Keep
  `debug` off in production config.
- **It runs outside all user middleware.** By the time it runs, a
  request-ID middleware (OBS-004) has already reset its ContextVar, and
  the handler's response goes straight to the server, bypassing that
  middleware's `send` wrapper (so no `X-Request-ID` header either). Have
  `RequestIdMiddleware` also store the ID on `scope["state"]` (OBS-004);
  the handler reads it back as `request.state.request_id`.

**How.**

```python
from fastapi import Request, status
from fastapi.responses import JSONResponse

PROBLEM_MEDIA_TYPE = "application/problem+json"


@app.exception_handler(Exception)
async def on_unhandled(request: Request, exc: Exception) -> JSONResponse:
    # No logging here: ServerErrorMiddleware re-raises and the server logs it.
    request_id = getattr(request.state, "request_id", None)
    body: dict[str, object] = {
        "type": "about:blank",
        "title": "Internal Server Error",
        "status": status.HTTP_500_INTERNAL_SERVER_ERROR,
        "detail": "An unexpected error occurred.",
    }
    if request_id:
        body["request_id"] = request_id
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=body,
        headers={"X-Request-ID": request_id} if request_id else None,
        media_type=PROBLEM_MEDIA_TYPE,
    )
```

In `RequestIdMiddleware` (OBS-004), next to setting the ContextVar:

```python
scope.setdefault("state", {})["request_id"] = rid
```

Register it alongside the `StarletteHTTPException` and
`RequestValidationError` handlers — FastAPI dispatches by exception type,
so the specific handlers still win for their types.

**When NOT to apply.** Never skip it in production if clients parse
error bodies. The one caveat: don't let the catch-all swallow
`HTTPException`/validation errors — those have their own handlers and
should keep their intended status codes, not collapse to 500.
