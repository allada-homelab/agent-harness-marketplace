---
type: Best-Practice Rule
title: Use `TypedDict(closed=True)` / `extra_items=` for strict JSON shapes
description: Use `TypedDict(closed=True)` / `extra_items=` for strict JSON shapes (PEP 728, Python 3.15+).
tags: [typing, schema]
x-bp-requires: python>=3.15 or typing-extensions>=4.13
---

**What.** PEP 728 (Python 3.15+; available earlier via `typing_extensions`)
adds `closed=True` to a `TypedDict` to reject untyped extra keys, and
`extra_items=SomeType` to type additional keys.

**Why.** A plain `TypedDict` silently *accepts* extra keys not in its
definition, so a TypedDict meant to model a fixed API contract says
nothing about unexpected fields and structural narrowing stays
incomplete. `closed=True` makes the contract actually closed;
`extra_items=` types an open-ended map with a known value type.

**How.**

```python
from typing import TypedDict   # or typing_extensions pre-3.15

class UserResponse(TypedDict, closed=True):   # no keys beyond these allowed
    id: int
    name: str

class Headers(TypedDict, extra_items=str):    # arbitrary string-valued keys
    content_type: str
```

**When NOT to apply.** Dictionaries that legitimately carry arbitrary
keys you don't model — leave them open. And on pre-3.15 without
`typing_extensions ≥ 4.13` (the release that moved `extra_items` to a
class argument), the syntax isn't available.
