---
type: Best-Practice Rule
title: Use builtin `frozendict` (PEP 814) for immutable, hashable mappings
description: Use builtin `frozendict` (PEP 814) for immutable, hashable mappings and shared defaults instead of mutable module-level dicts or unhashable `MappingProxyType`.
tags: [typing]
x-bp-requires: python>=3.15
---

**What.** On Python 3.15+, use the builtin `frozendict`
([PEP 814](https://peps.python.org/pep-0814/)) for constant lookup tables,
default mapping arguments, hashable cache keys, and immutable config dicts
instead of `dict` or `types.MappingProxyType`.

**Why.** Plain `dict` is mutable and unhashable: exposing a module-level
`DEFAULT_HEADERS: dict[str, str]` lets any caller mutate shared state, passing
a `dict` into a `@dataclass(frozen=True)` leaves the object unhashable, and
`MappingProxyType` is still only a read-only view over a mutable backing dict
(not hashable and not safely copy-free if anyone keeps a reference to the
underlying dict). `frozendict` is genuinely immutable, hashable when its
values are hashable, and O(1) to copy.

**How.**

```python
from dataclasses import dataclass

DEFAULT_HEADERS: frozendict[str, str] = frozendict({
    "accept": "application/json",
    "user-agent": "my-client/1.0",
})


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestSpec:
    url: str
    headers: frozendict[str, str] = DEFAULT_HEADERS


def fetch(url: str, headers: frozendict[str, str] = DEFAULT_HEADERS) -> None:
    merged = headers | {"x-request-id": "abc"}   # returns a new frozendict
    ...
```

**When NOT to apply.** Projects supporting Python < 3.15 (use
`collections.abc.Mapping` in signatures and `types.MappingProxyType` for
read-only module constants, or `tuple[tuple[K, V], ...]` when hashability is
required). Also avoid when values themselves are mutable containers (e.g.,
`list`), since `frozendict` only freezes the top-level mapping and will not be
hashable if a value is unhashable.
