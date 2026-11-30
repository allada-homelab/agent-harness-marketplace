---
type: Best-Practice Rule
title: Type decorators with `ParamSpec` so the wrapped function keeps its signature
description: "Type forwarding decorators with `ParamSpec` (`Callable[P, R] -> Callable[P, R]`, wrapper `*args: P.args, **kwargs: P.kwargs`, `Concatenate` for added parameters) so the wrapped signature survives."
tags: [typing]
---

**What.** A decorator, or any higher-order function that forwards
arguments to the function it wraps, takes `Callable[P, R]` and returns
`Callable[P, R]`, where `P` is a `ParamSpec` and `R` a type parameter.
Its wrapper takes `*args: P.args, **kwargs: P.kwargs`. A decorator that adds or removes a
leading parameter writes it with `Concatenate[X, P]`. Don't type a
wrapping decorator with a `TypeVar` bound to `Callable[..., Any]`.

**Why.** An unannotated decorator leaves the decorated function's
signature to the checker's inference, and that inference differs
between checkers. On mypy 2.4.1, a function decorated with `def
untyped(f): def wrapper(*args, **kwargs): return f(*args, **kwargs);
return wrapper` reveals as `Any`, and calling it with a `str` for its
`int` parameter is not reported. The `ParamSpec` version reports
`Argument 1 to "a" has incompatible type "str"; expected "int"`.
(basedpyright 1.40.2 happened to infer through this simple wrapper.) The
older `F = TypeVar("F", bound=Callable[..., Any])` form keeps the outer
signature. But it forces the wrapper's `*args`/`**kwargs` to `Any` and
needs a `cast` on `return wrapper`, so the wrapper body goes unchecked
([`typing.ParamSpec`](https://docs.python.org/3/library/typing.html#typing.ParamSpec);
[typing guide: generics](https://typing.python.org/en/latest/reference/generics.html)).

**How.**

```python
import functools
from collections.abc import Callable
from typing import Concatenate

def logged[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        print("calling", func.__name__)
        return func(*args, **kwargs)
    return wrapper

def with_attempts[**P, R](func: Callable[Concatenate[int, P], R]) -> Callable[P, R]:
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        return func(3, *args, **kwargs)     # supplies the leading int
    return wrapper
```

Below 3.12 the PEP 695 brackets are a syntax error, so declare the
parameters instead: `P = ParamSpec("P")`, `R = TypeVar("R")`, then
`def logged(func: Callable[P, R]) -> Callable[P, R]`.

**When NOT to apply.** A decorator that returns the original function
object unchanged, such as a registry, has no wrapper to check. It can
take and return a type parameter `F` bound to `Callable[..., object]`,
as in `register` below. A decorator that deliberately changes the signature (it
returns a coroutine, a property or a different type) annotates that
real output type instead of `Callable[P, R]`.

```python
_handlers: list[Callable[..., object]] = []

def register[F: Callable[..., object]](func: F) -> F:
    _handlers.append(func)
    return func
```
