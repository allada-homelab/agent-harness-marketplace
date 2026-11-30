---
type: Best-Practice Rule
title: On Python 3.14+, drop `from __future__ import annotations`
description: On Python 3.14+, drop `from __future__ import annotations` — deferred annotation evaluation (PEP 649/749) is the default.
tags: [typing, compatibility]
x-bp-requires: python>=3.14
---

**What.** Python 3.14 makes deferred annotation evaluation (PEP 649 +
PEP 749) the default, so `from __future__ import annotations` is no
longer needed for forward references or type-only annotations. Once a
project's floor is 3.14+, removing the import is reasonable cleanup —
but it is **optional**, not a correctness fix: the 3.14 docs mark the
import **deprecated**, yet it still works unchanged on 3.14 and removal
won't happen until after Python 3.13 reaches end-of-life (2029).

**Why.** Keeping a now-unnecessary import is harmless, but on a
3.14+-only codebase it's dead style that suggests the file predates the
default change. Removing it is a small clarity win — don't rush it, and
don't treat its presence as a bug.

**How.**

```python
# Python 3.14+ floor — forward refs work without the import
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mypackage.heavy import BigClass

def process(x: BigClass) -> None: ...
```

The `UP` ruff family does not (yet) remove the future import for you —
do it by hand when you raise `requires-python` to `>=3.14`.

**When NOT to apply.** Any project still supporting Python < 3.14 —
there `from __future__ import annotations` is still load-bearing for
forward refs and `if TYPE_CHECKING:` (PY-014). Keep `if TYPE_CHECKING:`
itself on all versions to prevent runtime import cycles (PY-014).
