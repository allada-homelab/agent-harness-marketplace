---
type: Best-Practice Rule
title: Register handlers against `StarletteHTTPException` to also catch routing 404/405
description: Register an RFC 9457 handler against `StarletteHTTPException` to also catch routing 404/405.
tags: [error-handling]
---

**What.** `fastapi.HTTPException` subclasses
`starlette.exceptions.HTTPException`. Starlette's router itself raises the
*base* class for "route not found" (404) and "method not allowed" (405).
Register your custom HTTP-error handler against
`from starlette.exceptions import HTTPException as StarletteHTTPException`.

**Why.** A handler bound to `fastapi.HTTPException` catches only what your
code raises explicitly. Requests to a nonexistent path bypass it and get
Starlette's raw default 404, so your API returns two different error
envelopes depending on whether the failure was application-level or
routing-level — and clients can't rely on a consistent shape.

**How.**

```python
from http import HTTPStatus

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"


@app.exception_handler(StarletteHTTPException)
async def on_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # Unified RFC 9457 problem+json shape (API-003), preserving headers like WWW-Authenticate
    body = {
        "type": "about:blank",
        "title": HTTPStatus(exc.status_code).phrase,
        "status": exc.status_code,
        "detail": str(exc.detail),
    }
    return JSONResponse(
        body,
        status_code=exc.status_code,
        headers=exc.headers,
        media_type=PROBLEM_MEDIA_TYPE,
    )
```

**When NOT to apply.** If you're satisfied with FastAPI's default error
bodies, you don't need a custom handler at all — the rule only matters
once you standardize on a custom envelope and need it applied uniformly.
