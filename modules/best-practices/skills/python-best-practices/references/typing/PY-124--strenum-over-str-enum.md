---
type: Best-Practice Rule
title: Use `enum.StrEnum`, not `class C(str, Enum)`
description: "Use `enum.StrEnum` instead of `class C(str, Enum)`: the mixin's `str()` and f-string give `C.X`, not the value, on 3.11+; migrating changes that output (ruff `UP042`)."
tags: [typing]
---

**What.** Define string-valued enums as `class Color(enum.StrEnum)`. Don't
mix `str` into `Enum` yourself.

**Why.** On 3.11+ a `(str, Enum)` member formats as its name:
`f"{Color.RED}"`, `str(Color.RED)` and `"%s" % Color.RED` all give
`'Color.RED'`, not `'red'` (live on 3.11, 3.12, 3.13, 3.14). Code that
builds a URL, a log field, a cache key or a SQL parameter from the member
gets the wrong string. `StrEnum` formats as its value (`'red'`) and is
still a `str`, so it compares and JSON-encodes as before. Ruff's `UP042`
flags the old form, but its fix is unsafe because the output changes.

**How.**

```python
import enum

class Color(enum.StrEnum):
    RED = "red"

assert f"{Color.RED}" == "red" == str(Color.RED)
```

When migrating, grep for code that relied on the `'Color.RED'` text
(f-strings, `str()`, `%s`, logs, stored keys) before applying the fix.

**When NOT to apply.** Code that must run on Python <3.11 (no
`StrEnum`; use `StrEnum` from `strenum` or keep the mixin and define
`__str__ = str.__str__`). An enum that deliberately shows its name in
`str()`, in which case keep `(str, Enum)` and add a comment saying so.
