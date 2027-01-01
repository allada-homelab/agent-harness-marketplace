---
type: Best-Practice Rule
title: Use `lazy import` (PEP 810) for heavy modules that most runs don't use
description: Use `lazy import` / `lazy from ... import` (PEP 810) for heavy modules most runs don't use; module scope only, never around side-effect imports.
tags: [performance]
x-bp-requires: python>=3.15
---

**What.** On Python 3.15+, mark top-level imports of costly modules that
only some code paths need as `lazy import x` or `lazy from x import y`.
The name is bound to a proxy, and the module loads the first time the
name is used. Measure with `python -X importtime` before and after.

**Why.** Top-level imports run at startup whether or not this run needs
them, so a CLI's `--help` pays for pandas. The old workaround, imports
inside functions, scatters dependencies through the code and hides them
from readers. `lazy` keeps them at the top of the file. In a run,
`-X importtime` showed no `decimal` import at all for `lazy import
decimal`, and a lazily imported module stayed out of `sys.modules` until
first use. A failed import is raised at first use, and its traceback
shows both the use site and the `lazy import` line.

**How.**

```python
lazy import pandas as pd                 # loads the first time pd is used
lazy from rich.console import Console


def main(argv: list[str]) -> int:
    if argv[1:] == ["--help"]:
        print(USAGE)                     # pandas and rich never load
        return 0
    df = pd.read_csv(argv[1])
    Console().print(df.head())
    return 0
```

Code that must also run before 3.15 can set `__lazy_modules__ =
["pandas"]` at module top. On 3.15+ plain `import pandas` is then lazy;
older versions treat it as an ordinary variable.

**When NOT to apply.** Imports whose side effects you depend on at
startup (plugin registration, codec registration, monkeypatching):
deferring them changes behavior. `lazy` is a `SyntaxError` inside
functions, class bodies and `try`/`except` blocks, and `lazy from x
import *` is not allowed. A missing optional dependency now fails at
first use instead of at startup, so make sure tests reach that path. Turn
on the process-wide `-X lazy_imports=all` / `PYTHON_LAZY_IMPORTS=all` only
if the whole dependency tree is tested that way.
