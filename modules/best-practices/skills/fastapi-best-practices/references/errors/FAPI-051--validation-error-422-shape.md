---
type: Best-Practice Rule
title: Override `RequestValidationError` to stabilize the 422 response shape and redact `"input"`
description: Override `RequestValidationError` with `status.HTTP_422_UNPROCESSABLE_CONTENT`, returning `problem+json` and omitting `exc.errors()` `"input"` so secrets/PII aren't reflected.
tags: [error-handling, input-validation]
---

**What.** Install `@app.exception_handler(RequestValidationError)` to
return the same RFC 9457 `application/problem+json` envelope (API-003)
with `status.HTTP_422_UNPROCESSABLE_CONTENT`, projecting only safe
fields (`field`, `message`, `type`) from `exc.errors()` and **never**
echoing Pydantic v2's `"input"` key.

**Why.** Two failure modes in FastAPI's default 422 response:

1. **Client coupling to Pydantic internals.** Pydantic's error shape
   changed between v1 and v2; owning a stable `problem+json` response
   with an `errors` extension member decouples clients from Pydantic
   upgrades.
2. **Secret and PII reflection via `"input"`.** Pydantic v2 includes
   `"input"` in every error dict by default. If a login or signup
   payload fails validation, echoing `exc.errors()` verbatim reflects
   submitted passwords, tokens, or PII back into responses and HTTP
   logs.

**How.**

```python
from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

PROBLEM_MEDIA_TYPE = "application/problem+json"


@app.exception_handler(RequestValidationError)
async def on_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    # Omit e["input"] so rejected passwords/tokens/PII are never reflected.
    errors = [
        {
            "field": ".".join(map(str, e["loc"])),
            "message": e["msg"],
            "type": e["type"],
        }
        for e in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "type": "https://api.example.com/problems/validation-error",
            "title": "Validation Error",
            "status": status.HTTP_422_UNPROCESSABLE_CONTENT,
            "detail": "Request validation failed.",
            "errors": errors,
        },
        media_type=PROBLEM_MEDIA_TYPE,
    )
```

(Starlette/FastAPI renamed `HTTP_422_UNPROCESSABLE_ENTITY` to
`HTTP_422_UNPROCESSABLE_CONTENT` per RFC 9110.)

**When NOT to apply.** Internal-only APIs where you control both ends
and pin Pydantic — even there, ensure sensitive endpoints never log raw
`exc.errors()` with `"input"` intact.
