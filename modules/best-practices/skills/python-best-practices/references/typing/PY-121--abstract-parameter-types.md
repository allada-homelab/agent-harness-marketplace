---
type: Best-Practice Rule
title: Take abstract, covariant parameter types; return concrete types
description: Take abstract, covariant parameter types (`Iterable`, `Sequence`, `Mapping`, `io.Reader`/`io.Writer`) and return concrete ones; an invariant `list[float]` parameter rejects `list[int]` and tuples.
tags: [typing]
---

**What.** Annotate a parameter with the widest type the body needs:
`Iterable`, `Sequence`, `Mapping` from `collections.abc`, or
`io.Reader` / `io.Writer` (3.14+) when only `.read()` / `.write()` is
called. Return concrete types (`list`, `dict`, `set`).

**Why.** `list` and `dict` are invariant, so a `list[float]` parameter
rejects a caller's `list[int]` and every tuple. basedpyright 1.40.2:
`"list[int]" is not assignable to "list[float]" ... Type parameter
"_T@list" is invariant ... Consider switching from "list" to "Sequence"
which is covariant`. `Sequence[float]` accepts both. Concrete returns
give callers the full API (`.append`, `.sort`) without a cast ([typing
best practices](https://typing.python.org/en/latest/reference/best_practices.html#argument-return-practices)).
Covariant parameters also let a narrowing predicate use `TypeIs`
(PY-069).

**How.**

```python
from collections.abc import Iterable, Mapping, Sequence

def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)

def render(env: Mapping[str, str]) -> list[str]:
    return [f"{k}={v}" for k, v in env.items()]

def unique(words: Iterable[str]) -> set[str]:
    return set(words)
```

**When NOT to apply.** A function that mutates its argument
(`names.append(...)`) keeps the concrete mutable type, `list[str]` or
`MutableSequence[str]`. For the return type of a `Protocol` or ABC
method, decide case by case. An abstract return there can be the
contract.
