---
type: Best-Practice Rule
title: Use PEP 695 generic syntax (3.12+)
description: Use PEP 695 inline generic syntax (`def foo[T]`, `class Foo[T]`, `type Alias = ...`) on Python 3.12+. Variance is inferred; ruff `UP040`/`UP046`/`UP047` flag legacy forms; PEP 696 defaults require 3.13.
tags: [typing, compatibility]
x-bp-requires: python>=3.12
---

**What.** On Python 3.12+, use the inline generic syntax introduced
by [PEP 695](https://peps.python.org/pep-0695/) — `def foo[T]() -> T`, `class Box[T]:`, `type Alias = list[int]` — instead of the older
`TypeVar` + `Generic[T]` + `TypeAlias` machinery.

```python
# PEP 695 — 3.12+
def first[T](items: list[T]) -> T:
    return items[0]

class Box[T]:
    def __init__(self, value: T) -> None:
        self.value = value

type JSON = dict[str, "JSON"] | list["JSON"] | str | int | float | bool | None
```

The equivalent in the pre-695 idiom:

```python
from typing import Generic, TypeVar, TypeAlias

T = TypeVar("T")

def first(items: list[T]) -> T:
    return items[0]

class Box(Generic[T]):
    def __init__(self, value: T) -> None:
        self.value = value

JSON: TypeAlias = "dict[str, JSON] | list[JSON] | str | int | float | bool | None"
```

**Why.** Three concrete benefits:

1. **Scoped type parameters.** With PEP 695, `T` exists only on the function or class it's declared on. With the old `T = TypeVar("T")`, `T` is module-global; two functions in the same file accidentally sharing `T` look like they share a type parameter (because they do, at the module level) when each really wanted its own. This causes subtle "should be independent" bugs in libraries with many generic helpers.
2. **No `typing` import for the common case.** Generic functions, classes, and aliases no longer need any `from typing import ...` line. Smaller import blocks, less ceremony.
3. **Real `type` statement.** The new `type Alias = ...` is a *statement*, not a variable assignment with a `TypeAlias` annotation. Forward references inside the alias (`type JSON = dict[str, "JSON"] | ...`) work lazily without `from __future__ import annotations`. Generic aliases (`type Pair[T] = tuple[T, T]`) work directly.

[PEP 696](https://peps.python.org/pep-0696/) layers type-parameter
defaults on top — `class Box[T = str]:` — but is **3.13+**, not
3.12. Pin your `requires-python` accordingly before relying on
defaults.

Ruff flags the legacy forms with three stable rules (no preview flag
needed in ruff 0.17.3): `UP040` (type alias), `UP046` (generic class)
and `UP047` (generic function). All three fixes are **unsafe**. `UP046`
can change a class's variance, because PEP 695 parameters get inferred
variance where the old `TypeVar` declared it. So plain `ruff check
--fix` does nothing here. Review the rewrite with `ruff check
--select UP040,UP046,UP047 --unsafe-fixes --diff` before applying it.

Two legacy names are deprecated outright. `typing.TypeAlias` has been
deprecated since 3.12 in favour of the `type` statement, with no
removal planned. `typing.AnyStr` has been deprecated since 3.13 and is
scheduled for removal in 3.18. Replace it with a constrained type
parameter:

```python
def concat[S: (str, bytes)](a: S, b: S) -> S:   # was: (a: AnyStr, b: AnyStr) -> AnyStr
    return a + b
```

Neither emits a runtime warning on 3.15.2 (`python -W error -c "from
typing import AnyStr"` imports cleanly), so only review or a type
checker finds them ([`typing` deprecation
timeline](https://docs.python.org/3/library/typing.html#deprecation-timeline-of-major-features)).

**How.** Migrate one declaration at a time:

```python
# Generic class with a bound
class Repository[ItemT: BaseItem]:
    def get(self, id: int) -> ItemT: ...

# Generic class with a constraint (multiple specific types)
class Comparable[T: (int, float, str)]:
    def cmp(self, a: T, b: T) -> int: ...

# Variance is inferred from how T is used; there is no syntax to declare it
class Producer[T]:                 # T only in return position -> covariant
    def __init__(self, value: T) -> None:
        self._value = value
    def get(self) -> T:
        return self._value

class Sink[T]:                     # T only in parameter position -> contravariant
    def put(self, item: T) -> None: ...

# Generic alias (3.12+)
type Pair[T] = tuple[T, T]
type Result[T, E] = T | E
```

PEP 695 type parameters have **inferred** variance ([`typing`
docs](https://docs.python.org/3/library/typing.html#typing.TypeVar)).
basedpyright 1.40.2 and mypy 2.4.1 both accept `Producer[int]` where
`Producer[object]` is expected, and `Sink[object]` where `Sink[int]` is
expected. Only a legacy `TypeVar(..., covariant=True)`,
`contravariant=True` or `infer_variance=True` sets variance by hand. A
legacy `TypeVar` without any of these is invariant.

**When NOT to apply.** Two cases:

1. **Libraries supporting Python < 3.12.** The PEP 695 syntax is a parse-time feature; older interpreters can't even *import* the file. Use `typing.TypeVar` + `Generic` until you can drop 3.11.
2. **Code relying on `TypeVar` introspection at runtime.** Some libraries (older versions of pydantic, attrs internals) reflect on `__type_params__` / `__parameters__`. PEP 695 changes how those attributes are populated; spot-check the library before bulk migration.
