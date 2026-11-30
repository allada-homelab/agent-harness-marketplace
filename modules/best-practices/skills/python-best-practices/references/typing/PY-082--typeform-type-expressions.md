---
type: Best-Practice Rule
title: Use `TypeForm[T]` for functions that accept a type expression at runtime
description: Use `TypeForm[T]` (PEP 747) for functions that accept a type expression at runtime, instead of `type[T]` or `Any`.
tags: [typing]
x-bp-requires: python>=3.15 or typing-extensions>=4.13
---

**What.** PEP 747 (Python 3.15+; `typing_extensions` earlier) introduces
`TypeForm[T]` — the correct annotation for a parameter that receives a
*type expression* such as `int | None`, `list[str]`, or `Annotated[X, ...]`
at runtime.

**Why.** Before `TypeForm`, such parameters had to be typed `type[T]`
(wrong — `type[T]` rejects unions and special forms) or `Any` (unsound,
no checking). Runtime validators, adapters, and converters that take "a
type to validate against" finally have a precise, checkable type.

**How.**

```python
from typing import TypeForm   # or typing_extensions pre-3.15

def validate[T](shape: TypeForm[T], value: object) -> T:
    ...

validate(int | None, x)        # accepted; type[T] would reject the union
```

**When NOT to apply.** Parameters that only ever receive a concrete
class (not a union or special form) — `type[T]` is the right, narrower
type there.
