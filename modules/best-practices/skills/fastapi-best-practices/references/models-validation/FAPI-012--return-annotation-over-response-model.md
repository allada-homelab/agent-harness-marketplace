---
type: Best-Practice Rule
title: Prefer a return-type annotation over `response_model=` when the shapes match
description: Prefer a return-type annotation over `response_model=` when the shapes match.
tags: [typing, schema]
---

**What.** When the handler returns exactly the declared type, annotate
the return (`-> Item`, `-> list[Item]`) and drop `response_model=`.
Reserve `response_model=` for the case where the *returned object* differs
from what should be serialized (returning an ORM row or `dict` to be
coerced).

**Why.** The return annotation gives type checkers, the IDE, and Pydantic
the same filtering/validation information `response_model=` does — plus
static analysis FastAPI can't get from a decorator argument. A redundant
`response_model=Item` on a `-> Item` handler is noise, and if the two ever
drift apart the behavior gets confusing.

**How.**

```python
@router.get("/items/{item_id}")
async def get_item(item_id: int) -> Item:      # no response_model needed
    return await load_item(item_id)

# response_model earns its place when the return type is broader:
@router.get("/raw", response_model=Item)
async def raw() -> Any:
    return some_orm_row
```

**When NOT to apply.** When you deliberately return a wider type
(`-> Any`, `-> dict`, an ORM object) and want FastAPI to coerce/filter it
to a narrower schema — that's exactly what `response_model=` is for.
