---
type: Best-Practice Rule
title: Document media types with `response_class=` / `responses=` when returning a `Response` directly
description: Document custom `Response` media types with `response_class=` / `responses=`; only add `response_model=None` for mixed union returns (`Item | Response`).
tags: [documentation, schema]
---

**What.** When a path operation returns a `Response` subclass directly
(`StreamingResponse`, `FileResponse`, `PlainTextResponse`), declare
`response_class=` (when the subclass fixes a `media_type`) or
`responses={200: {"content": {"text/csv": {}}}}` (when `media_type` is
passed per instance, as with `StreamingResponse`) so OpenAPI documents
the actual media type. Only add `response_model=None` when the return
annotation is a union (`Item | Response`) or non-`Response` type that
would otherwise make FastAPI build a Pydantic response model.

**Why.** FastAPI automatically skips Pydantic response-model generation
when a route's return annotation is a `Response` subclass like
`-> StreamingResponse` — `response_model=None` is redundant there and
only required for mixed returns (`-> Item | Response`). Meanwhile,
`StreamingResponse` has no fixed default `media_type`, so without
`responses={200: {"content": {"text/csv": {}}}}`, OpenAPI advertises an
empty or wrong media type to Swagger UI and generated clients.

**How.**

```python
from fastapi.responses import StreamingResponse

@router.get(
    "/export",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}, "description": "CSV export"}},
)
async def export() -> StreamingResponse:
    return StreamingResponse(row_generator(), media_type="text/csv")


# Mixed return type: response_model=None is required because FastAPI cannot
# build a Pydantic response field for a union containing Response.
@router.get("/items/{item_id}/download", response_model=None)
async def get_or_redirect(item_id: int) -> ItemOut | RedirectResponse:
    ...
```

**When NOT to apply.** Ordinary JSON endpoints returning Pydantic models
or dicts — let FastAPI's default `JSONResponse` and schema generation do
their job; don't set `response_class` or `response_model=None` you don't
need.
