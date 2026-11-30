---
type: Best-Practice Rule
title: Set `response_model_exclude_unset=True` for sparse/partial-record responses
description: Set `response_model_exclude_unset=True` for sparse/partial-record responses (not inbound `PATCH` — see `FAPI-102`).
tags: [schema]
---

**What.** On endpoints returning records where many optional fields are
typically absent (a sparse profile), set
`response_model_exclude_unset=True` so only the fields the handler
actually set are serialized.

**Why.** Without it, every optional field with a default (`None`, `""`,
`[]`) appears in every response. That bloats payloads and erases the
distinction between "the server explicitly set this to `None`" and "the
server never populated this field" — useful for sparse projections and
partial fieldsets. (For *inbound* `PATCH` request payloads, use
`payload.model_dump(exclude_unset=True)` on the input model instead —
see FAPI-102.)

**How.**

```python
@router.get("/items/{item_id}", response_model_exclude_unset=True)
async def get_item(item_id: int) -> Item:
    return await load_item(item_id)
```

`response_model_exclude_none=True` and `_exclude_defaults=True` are
related knobs for adjacent cases.

**When NOT to apply.** Clients that expect a fixed, fully-populated schema
(strongly-typed generated clients that don't tolerate missing keys) are
better served by always emitting every field. Don't toggle this globally
without checking consumers.
