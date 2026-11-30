---
type: Best-Practice Rule
title: Group query/header/cookie parameters into Pydantic models and bound collection `limit`
description: Group 3+ query, header, or cookie parameters into Pydantic models (`Annotated[Params, Query()]`) and always bound collection `limit`.
tags: [input-validation, resource-limits]
x-bp-requires: fastapi>=0.115
---

**What.** When an endpoint accepts 3+ query, header, or cookie
parameters (pagination, filters, sorting), group them into a Pydantic
`BaseModel` and inject it via `Annotated[Params, Query()]` (or
`Header()` / `Cookie()`). Always put explicit bounds on pagination
`limit` (`Field(default=50, ge=1, le=200)`).

**Why.** Flat parameter lists repeat validation rules across every list
endpoint, make cross-field validation (`start <= end`) awkward, and
frequently leave `limit: int = 50` unbounded — letting a single
`?limit=10000000` request exhaust DB and worker memory. FastAPI 0.115+
natively expands Pydantic models inside `Query()`, `Header()`, and
`Cookie()`, giving reusable schemas, cross-field `@model_validator`
checks, `ConfigDict(extra="forbid")` to reject typo'd query params, and
clean OpenAPI documentation.

**How.**

```python
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field, model_validator


class EventQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=50, ge=1, le=200)
    cursor: str | None = None
    order: Literal["asc", "desc"] = "desc"
    since: datetime | None = None
    until: datetime | None = None

    @model_validator(mode="after")
    def check_date_range(self) -> "EventQuery":
        if self.since and self.until and self.since > self.until:
            raise ValueError("'since' must be <= 'until'")
        return self


@router.get("/events")
async def list_events(params: Annotated[EventQuery, Query()]) -> Page[Event]:
    ...
```

**When NOT to apply.** Endpoints with 1–2 trivial parameters
(`q: str | None = None`), or apps on FastAPI <0.115 (use a dependency
class with `Depends()` instead — still enforce `ge=1, le=200` on
`limit`).
