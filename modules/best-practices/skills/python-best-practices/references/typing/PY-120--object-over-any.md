---
type: Best-Practice Rule
title: Use `object`, not `Any`, for parameters that accept any value
description: Type any-value parameters as `object`, not `Any`, and ignored-return callbacks as `Callable[..., object]`, not `Any` or `None`; comment every remaining `Any` (ruff `ANN401`).
tags: [typing]
---

**What.** A parameter that accepts literally any value is typed
`object`. A callback whose return value is ignored is typed
`Callable[..., object]`, not `Callable[..., Any]` or
`Callable[..., None]`. Every `Any` that remains carries a comment that
says why. Ruff's `ANN401` flags `Any` parameter annotations.

**Why.** `Any` switches checking off, and `object` keeps it on. The
[`typing` docs](https://docs.python.org/3/library/typing.html#the-any-type)
put it this way: "Use `object` to indicate that a value could be any
type in a typesafe manner. Use `Any` to indicate that a value is
dynamically typed." On basedpyright 1.40.2, `def f(o: Any) -> str:
return o.nope()` passes, and the same body with `o: object` reports
`Cannot access attribute "nope" for class "object"`. A
`Callable[[int], None]` callback rejects valid callbacks that return a
value. mypy 2.4.1: `Argument 2 to "none_cb" has incompatible type
"Callable[[int], int]"; expected "Callable[[int], None]"`.

**How.**

```python
from collections.abc import Callable
from typing import Any

def to_text(value: object) -> str:          # narrow with isinstance before use
    if isinstance(value, bytes):
        return value.decode()
    return str(value)

def on_each(items: list[int], callback: Callable[[int], object]) -> None:
    for item in items:
        callback(item)                      # return value ignored

def parse(payload: dict[str, Any]) -> None:  # Any: value types depend on the key
    ...
```

```toml
[tool.ruff.lint]
extend-select = ["ANN401"]
```

**When NOT to apply.** `Any` is still right where the type is
genuinely dynamic or cannot be written. Examples are `dict[str, Any]`
for JSON whose value types depend on the key (consider a `TypedDict`,
PY-015), `Callable[..., Any]` for "any callable", and an invariant
generic such as `Future[Any]` ([typing
guide](https://typing.python.org/en/latest/guides/writing_stubs.html)).
Comment each one.
