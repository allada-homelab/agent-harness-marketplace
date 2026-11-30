---
type: Best-Practice Rule
title: Default dataclasses to `@dataclass(slots=True, kw_only=True)`
description: Default dataclasses to `@dataclass(slots=True, kw_only=True)` (plus `frozen=True` for value objects) to save memory, reject typo'd attributes, and keep field evolution safe.
tags: [typing, memory]
---

**What.** Annotate internal record dataclasses with `@dataclass(slots=True,
kw_only=True)`, and add `frozen=True` for value objects and config structs
that should be immutable and hashable (pairs with PY-015).

**Why.** Plain `@dataclass` creates an instance `__dict__` per object, allows
silently adding mistyped attributes (`obj.tiemout = 5`), and accepts positional
arguments that break callers whenever fields are reordered or a subclass adds
required fields after a parent's defaulted field:

1. **`slots=True`** eliminates per-instance `__dict__` overhead (smaller memory
   footprint, faster attribute lookup) and turns typo'd attribute assignments
   into an immediate `AttributeError`.
2. **`kw_only=True`** makes call sites self-documenting, prevents swapped
   same-type arguments (`Point(y, x)` vs `Point(x=..., y=...)`), and lets
   subclasses add required fields even when a base dataclass has defaults.
3. **`frozen=True`** turns value objects into hashable, safe-to-share keys
   (sets, dict keys, `functools.lru_cache`) and prevents accidental mutation
   across call boundaries.

**How.**

```python
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True, kw_only=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_s: float = 0.25


@dataclass(slots=True, kw_only=True)
class JobState:
    job_id: str
    attempts: int = 0
    errors: list[str] = field(default_factory=list)
```

For `frozen=True` updates, return a new instance via `dataclasses.replace(policy, max_attempts=5)`.

**When NOT to apply.** Small, inherently positional 2- or 3-field tuples
(`Point(x, y)`, `Range(start, end)`) where positional construction is the
idiom — keep `slots=True` and drop `kw_only=True`. Drop `slots=True` only
when a framework or mixin requires `__dict__` (e.g. dynamic attribute
attachment, `cached_property` without an explicit `__dict__` slot, or
multiple inheritance of two slotted classes with non-empty slots).
