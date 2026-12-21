---
type: Best-Practice Rule
title: "Type lifespan state: yield a `TypedDict`, read it through one typed dependency"
description: "Type lifespan state: yield a `TypedDict` and read it through one `async def` dependency that casts to `Request[AppState]`; never annotate a route parameter as `Request[AppState]`."
tags: [typing]
x-bp-requires: starlette>=0.52
generated: {by: "process:defect-fix", at: "2026-12-21T04:34:47.869474Z"}
---

**What.** Instead of setting attributes on `app.state`, let
`lifespan` yield a `TypedDict` of the resources it created. Starlette
gives every request a shallow copy of it as `request.state`. Read it in
one dependency that casts the request to `Request[AppState]` and returns
the typed resource. Never annotate a route or dependency parameter as
`Request[AppState]` itself.

**Why.** `app.state.pool` is an untyped attribute bag: a typo or a renamed
key fails at request time, not in the type checker. Starlette 0.52.0 made
`Request` generic over its state and added dictionary-style access, so
`request.state["http"]` has the `TypedDict`'s value type, and a lifespan
that yields a wrong key is a type error (pyright: `"htp" is an undefined
item in type "AppState"`). The FastAPI trap: FastAPI does not recognize a
parameterized `Request[AppState]` parameter as the request object. It
treats it as a Pydantic field, and the app fails at import (FastAPI
0.162.0: `FastAPIError: Invalid args for response field!`). The `cast`
in one dependency keeps the typing and avoids that failure.

**How.**

```python
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, TypedDict, cast

import httpx
from fastapi import Depends, FastAPI, Request


class AppState(TypedDict):
    http: httpx.AsyncClient


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[AppState]:
    async with httpx.AsyncClient(timeout=10.0) as http:
        yield {"http": http}


async def get_http(request: Request) -> httpx.AsyncClient:  # async def avoids threadpool hop (FAPI-098)
    return cast("Request[AppState]", request).state["http"]


Http = Annotated[httpx.AsyncClient, Depends(get_http)]
app = FastAPI(lifespan=lifespan)


@app.get("/")
async def root(http: Http) -> dict[str, str]:
    r = await http.get("https://example.com")
    return {"status": str(r.status_code)}
```

**When NOT to apply.** Below Starlette 0.52 there is no dictionary-style
access; keep `app.state` attributes. On FastAPI 0.166 and later, a
lifespan dependency (FAPI-005) is the simpler default. The per-request copy is shallow, so
it suits handles (pools, clients), not values a request reassigns, and
FAPI-005's per-worker caveat applies unchanged. An app with one resource
and no type checker gains little.
