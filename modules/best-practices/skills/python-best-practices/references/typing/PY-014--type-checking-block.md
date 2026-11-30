---
type: Best-Practice Rule
title: "`TYPE_CHECKING` block + `from __future__ import annotations`"
description: Use `if TYPE_CHECKING:` for type-only imports + `from __future__ import annotations` on Python <3.14 for forward refs (on 3.14+ deferred evaluation is default — see PY-080).
tags: [typing, performance]
---

**What.** When an import is needed *only* for type annotations,
put it behind `if TYPE_CHECKING:` and add `from __future__ import
annotations` to the file.

```python
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from mypackage.heavy_module import BigClass

def process(items: Sequence[BigClass]) -> None:
    ...
```

**Why.** Two failure modes from getting this wrong:

1. **Circular imports.** Module A imports B for a type annotation; B imports A for a type annotation. Without `TYPE_CHECKING`, the import cycle is real and at least one module fails to load. With `TYPE_CHECKING`, the imports happen only for the type checker, not at runtime.
2. **Import-time performance.** `mypackage.heavy_module` may be slow to import (lots of dependencies, large LUTs at module level). If you only need its types for annotations, importing it at runtime is pure cost.

`from __future__ import annotations` (PEP 563) makes all
annotations strings at runtime, deferring evaluation. Combined with
`TYPE_CHECKING`, this lets you write annotations that reference
modules that aren't imported at runtime — pyright and mypy still see
the types, but Python itself never evaluates them.

On **Python 3.14+**, deferred annotation evaluation (PEP 649/749) is the
default, so `from __future__ import annotations` can be dropped (see PY-080),
while the `if TYPE_CHECKING:` guard remains necessary to break runtime import
cycles.

**How.**

```python
# my_module.py
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # only the type checker sees these
    from .other import OtherClass
    from collections.abc import Iterable

class MyClass:
    def process(self, items: Iterable[OtherClass]) -> None:
        # body — no need to import OtherClass for runtime
        for item in items:
            self._handle(item)
```

**The "runtime needs the type" exception.** Some libraries
(`pydantic.BaseModel`, FastAPI, attrs with validators) introspect
annotations at runtime via `typing.get_type_hints()`. For those,
`TYPE_CHECKING` *doesn't work* — the type needs to actually be
importable. In those modules, import normally (without the
`TYPE_CHECKING` block) for the runtime-introspected types, and use
`TYPE_CHECKING` only for purely-static annotations.

**When NOT to apply.** Single-file scripts and small modules where
circular imports aren't a concern — the boilerplate isn't worth it.
For libraries and larger applications: default to `TYPE_CHECKING`
for type-only imports.
