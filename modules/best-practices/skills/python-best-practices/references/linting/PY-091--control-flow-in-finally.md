---
type: Best-Practice Rule
title: Never `return` / `break` / `continue` out of a `finally` block
description: Never `return` / `break` / `continue` out of a `finally` block (ruff `B012`; PEP 765 makes it a `SyntaxWarning` on 3.14).
tags: [error-handling, linting]
---

**What.** A `return`, `break`, or `continue` that exits a `finally`
block silently swallows any in-flight exception and discards the `try`
block's return value. Python 3.14 (PEP 765) emits a `SyntaxWarning` for
it; ruff's `B012` already flags it.

**Why.** This is a classic footgun: an exception propagating out of
`try` is *cancelled* the moment `finally` executes a `return`, so errors
vanish with no trace and the function returns a value the author didn't
intend. It almost always indicates a logic mistake, not a deliberate
choice.

**How.**

```python
# wrong — the return in finally eats any exception from do_work()
def f():
    try:
        return do_work()
    finally:
        return cleanup()        # B012 / SyntaxWarning

# right — let finally do cleanup only; return outside it
def f():
    try:
        return do_work()
    finally:
        cleanup()
```

Treat the 3.14 warning as an error in CI:
`filterwarnings = ["error::SyntaxWarning"]` in pytest, plus ruff `B012`.

**When NOT to apply.** None — there's no correct use. If you think you
need it, restructure so the control-flow statement lives outside the
`finally`.
