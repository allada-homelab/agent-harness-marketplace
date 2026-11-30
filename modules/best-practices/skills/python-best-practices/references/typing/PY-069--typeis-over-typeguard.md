---
type: Best-Practice Rule
title: Prefer `TypeIs` over `TypeGuard` for narrowing predicates
description: Prefer `TypeIs` (PEP 742) over `TypeGuard` for narrowing predicates — it narrows both branches so `assert_never` works. The narrowed type must be consistent with the parameter, and the unchecked body must be tested.
tags: [typing]
x-bp-requires: python>=3.13 or typing-extensions>=4.10
---

**What.** For user-defined type-narrowing predicates, return
[`TypeIs[T]`](https://peps.python.org/pep-0742/) (PEP 742, Python
3.13+ — or `typing_extensions ≥ 4.10` on older interpreters) rather
than the older `TypeGuard[T]`.

```python
from typing import TypeIs, assert_never

class Cat:
    ...

class Dog:
    ...

Animal = Cat | Dog

def is_cat(a: Animal) -> TypeIs[Cat]:
    return isinstance(a, Cat)

def describe(a: Animal) -> str:
    if is_cat(a):
        return f"cat {a}"           # narrowed to Cat
    else:
        return f"dog {a}"           # narrowed to Dog (NOT Animal)
```

**Why.** `TypeGuard` only narrows in the **positive** branch:

```python
from typing import TypeGuard, assert_never

def is_cat(a: Animal) -> TypeGuard[Cat]:
    return isinstance(a, Cat)

def describe(a: Animal) -> str:
    if is_cat(a):
        return f"cat {a}"           # narrowed to Cat — OK
    elif isinstance(a, Dog):
        return f"dog {a}"           # narrowed to Dog — OK
    else:
        assert_never(a)             # ERROR — TypeGuard didn't subtract Cat, so a is Cat, not Never
```

In the `else` branch, `TypeGuard` does *not* subtract `Cat` from `Animal`
(`Cat | Dog`), so after eliminating `Dog` the type checker still thinks `a`
can be `Cat` and rejects `assert_never(a)`. That breaks exhaustiveness checks
on union types — the most common reason to write a narrowing predicate in the
first place.

`TypeIs[T]` does the right thing in both branches: positive branch
narrows to `T`, negative branch narrows to `Original - T`. This is
the behavior most users expected from `TypeGuard` and is the reason
PEP 742 exists.

**How.** Default to `TypeIs[T]` everywhere. The narrowed type must be
consistent with the parameter type, so take a covariant parameter
(`Sequence`, not `list`) when the predicate narrows a container's
element type:

```python
from collections.abc import Sequence
from typing import TypeIs

def is_str_seq(xs: Sequence[object]) -> TypeIs[Sequence[str]]:
    return all(isinstance(x, str) for x in xs)

def total_length(xs: Sequence[object]) -> int:
    if is_str_seq(xs):
        return sum(len(s) for s in xs)   # xs: Sequence[str]
    return 0
```

The `list` version is rejected. basedpyright 1.40.2 reports `Return
type of TypeIs ("list[str]") is not consistent with value parameter
type ("list[object]")` for `def is_str_list(xs: list[object]) ->
TypeIs[list[str]]`.

The checker does not verify the predicate's body. A `TypeIs` function
must return `True` if and only if its argument is of the narrowed type.
A body that returns `True` for the wrong values narrows the wrong values
in both branches, and nothing reports it. Give each predicate a unit
test ([typing guide: type
narrowing](https://typing.python.org/en/latest/guides/type_narrowing.html)).

For pre-3.13 support: `from typing_extensions import TypeIs`. Same
semantics; same name.

**When NOT to apply.** The [`typing`
docs](https://docs.python.org/3/library/typing.html#typing.TypeIs) name
the two cases where `TypeIs` cannot be used and `TypeGuard` stays:

1. **The narrowed type is not consistent with the input type**, such as `list[object]` to `list[int]`. `TypeGuard` accepts that, but it is unsafe on an invariant container. Code that appends to the narrowed `list[int]` corrupts a caller's `list[bool]`. Prefer reshaping the parameter to `Sequence[object]` so that `TypeIs` applies.
2. **The function does not return `True` for every instance of the narrowed type.** An example is a check that also requires a non-empty string. `TypeIs` would then narrow the `else` branch to "not `str`", which is wrong for the empty string.
