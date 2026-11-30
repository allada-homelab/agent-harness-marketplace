---
type: Best-Practice Rule
title: Return RFC 9457 `application/problem+json` bodies for HTTP API errors
description: Return RFC 9457 `application/problem+json` bodies (`type`, `title`, `status`, string `detail`, structured extensions) uniformly across all HTTP API errors.
tags: [error-handling, compatibility]
---

**What.** Send every error as an RFC 9457 problem details object with
media type `application/problem+json`. It has `type` (a URI that
identifies the problem type — the machine-readable error code), `title`
(a short summary, fixed per type), `status` (the HTTP status code),
`detail` (a human-readable *string* about this occurrence), an optional
`instance`, and structured extension members (`item_id`, `errors`,
`request_id`) for machine-readable data. Produce it across all exception
handlers (FAPI-050, FAPI-051, FAPI-052) so routing 404/405, validation
422, unhandled 500, and domain errors share one uniform contract.

**Why.** A string `detail` forces clients to pattern-match English prose
(brittle and breaks on wording changes), while a bespoke `{"detail":
{"code": ...}}` envelope forces every client and gateway to learn a
one-off schema. RFC 9457 (which obsoletes RFC 7807) is the standard
format, and it specifies where each part goes: "Consumers MUST use the
"type" URI ... as the problem type's primary identifier", and "Consumers
SHOULD NOT parse the "detail" member for information; extensions are
more suitable". A dict in `detail` breaks the format: "If a member's
value type does not match the specified type, the member MUST be
ignored". OBS-001's readiness 503 already uses `application/problem+json`,
so one format covers the entire API.

**How.**

```python
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"
app = FastAPI()


class Problem(Exception):
    def __init__(self, status: int, type_: str, title: str, detail: str, **ext: object) -> None:
        self.status = status
        self.body = {"type": type_, "title": title, "status": status, "detail": detail, **ext}


@app.exception_handler(Problem)
async def on_problem(request: Request, exc: Problem) -> JSONResponse:
    return JSONResponse(exc.body, status_code=exc.status, media_type=PROBLEM_MEDIA_TYPE)


@app.exception_handler(StarletteHTTPException)  # also routing 404/405 (FAPI-050)
async def on_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    body = {
        "type": "about:blank",
        "title": HTTPStatus(exc.status_code).phrase,
        "status": exc.status_code,
        "detail": str(exc.detail),
    }
    return JSONResponse(
        body, status_code=exc.status_code, headers=exc.headers, media_type=PROBLEM_MEDIA_TYPE
    )


@app.get("/items/{item_id}")
async def get_item(item_id: int) -> dict[str, int]:
    raise Problem(
        404,
        "https://api.example.com/problems/item-not-found",
        "Item not found",
        f"No item with id {item_id}.",
        item_id=item_id,
    )
```

`about:blank` is the RFC's type for "nothing beyond the status code"; its
`title` should be the status phrase. For your own types, use absolute
URIs (the RFC recommends them), ideally ones that resolve to
documentation, or define a small enum/catalog of problem types so codes
stay consistent.

**When NOT to apply.** Don't change the error shape of an API that is
already published without a new major version (FAPI-006): clients that
parse `{"detail": ...}` break. For tiny single-consumer internal tools
where no client branches on error types, FastAPI's default `HTTPException`
is simpler.
