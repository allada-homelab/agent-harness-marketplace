---
type: Best-Practice Rule
title: Document media types with `response_class=` / `responses=` when returning a `Response` directly
description: Document custom `Response` media types with `response_class=` / `responses=`; only add `response_model=None` for mixed union returns (`Item | Response`).
tags: [documentation, schema]
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:40.013584Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:40.013584Z", x-bp-against: "FastAPI 0.168.3 (be154114d8e4)"}
sources:
  - {id: "fastapi-custom-response", resource: "https://github.com/fastapi/fastapi/blob/be154114d8e4/docs/en/docs/advanced/custom-response.md"}
  - {id: "fastapi-stream-data", resource: "https://github.com/fastapi/fastapi/blob/be154114d8e4/docs/en/docs/advanced/stream-data.md"}
---

**What.** When a path operation returns a `Response` subclass directly
(`StreamingResponse`, `FileResponse`, `PlainTextResponse`), declare
`response_class=` (when the subclass fixes a `media_type`) or
`responses={200: {"content": {"text/csv": {}}}}` (when `media_type` is
passed per instance, as with a directly returned `StreamingResponse`) so
OpenAPI documents the actual media type. For a stream, follow FastAPI's
Stream Data style instead of returning a `StreamingResponse` directly:
declare a `StreamingResponse` subclass that sets `media_type`, pass it as
`response_class=`, and `yield` the chunks from the path operation. Only add `response_model=None` when the return
annotation is a union (`Item | Response`) or non-`Response` type that
would otherwise make FastAPI build a Pydantic response model.

**Why.** FastAPI automatically skips Pydantic response-model generation
when a route's return annotation is a `Response` subclass like
`-> StreamingResponse` — `response_model=None` is redundant there and
only required for mixed returns (`-> Item | Response`). Meanwhile,
`StreamingResponse` has no fixed default `media_type`, so without a
subclass that sets one (or `responses={200: {"content": {"text/csv": {}}}}`),
OpenAPI advertises an empty or wrong media type to Swagger UI and generated
clients. The FastAPI docs say of returning a `StreamingResponse` directly:
"you should probably follow the style in Stream Data, it's much more
convenient and handles cancellation behind the scenes for you."
Yielding from the path operation needs FastAPI 0.134.0; on older versions
return the `StreamingResponse` directly with `media_type=` and the
`responses=` entry.

**How.**

```python
from collections.abc import AsyncIterable

from fastapi.responses import StreamingResponse


class CSVStreamingResponse(StreamingResponse):
    media_type = "text/csv"  # sets Content-Type and the OpenAPI media type


@router.get(
    "/export",
    response_class=CSVStreamingResponse,
    responses={200: {"description": "CSV export"}},
)
async def export() -> AsyncIterable[str]:
    async for row in row_generator():
        yield row  # each chunk goes to the response as is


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
