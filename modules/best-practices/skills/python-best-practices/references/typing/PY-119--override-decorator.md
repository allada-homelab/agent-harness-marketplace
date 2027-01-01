---
type: Best-Practice Rule
title: Mark overriding methods with `@override`
description: Mark every overriding method with `@override` (PEP 698) so a renamed or removed base method becomes a type error; basedpyright `reportImplicitOverride` flags unmarked overrides.
tags: [typing]
x-bp-requires: python>=3.12 or typing-extensions>=4.4
x-bp-optional: true
---

**What.** Every method that overrides a base-class method carries
[`@typing.override`](https://docs.python.org/3/library/typing.html#typing.override)
(PEP 698; `typing_extensions.override` before 3.12). On basedpyright,
`reportImplicitOverride` (on under `"recommended"`, PY-092) flags an
override that lacks the decorator.

**Why.** When a base method is renamed or removed, an unmarked override
stays orphaned. It still defines a method, nothing calls it any more,
and no check fails. With `@override`, the checker reports the broken
link. basedpyright 1.40.2 on a misspelled override: `Method "runn" is
marked as override, but no base method of same name is present`.
Under `"recommended"` it also warns on the unmarked one: `Method "run"
is not marked as override but is overriding a method in class "Base"
(reportImplicitOverride)`.

**How.**

```python
from typing import override   # before 3.12: from typing_extensions import override

class Transport:
    def send(self, data: bytes) -> None: ...

class HTTPTransport(Transport):
    @override
    def send(self, data: bytes) -> None: ...
```

**When NOT to apply.** Never for a real override in type-checked code.
The decorator does nothing at runtime (it only sets `__override__`), so
in code that no type checker runs over it is documentation only.
