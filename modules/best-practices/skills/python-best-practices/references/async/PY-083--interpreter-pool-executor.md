---
type: Best-Practice Rule
title: Use `InterpreterPoolExecutor` for CPU-bound work on Python 3.14+
description: On Python 3.14+, use `concurrent.futures.InterpreterPoolExecutor` for CPU-bound work needing process-like isolation at thread-like cost.
tags: [concurrency, performance]
x-bp-requires: python>=3.14
---

**What.** `concurrent.futures.InterpreterPoolExecutor` (Python 3.14,
PEP 734) runs each worker in its own subinterpreter on a background
thread — process-like isolation (each interpreter has independent state)
at closer-to-thread overhead, with no separate process to spawn.

**Why.** `ProcessPoolExecutor` pays full process-startup and
pickling-IPC cost. For CPU-bound *pure-Python* work where that startup
cost dominates, an interpreter pool is a lighter option with the same
"no shared GIL contention" benefit. It complements PY-040 (asyncio is
for I/O; CPU-bound work goes to an executor) by adding a third executor
choice.

**How.**

```python
# concurrent.interpreters has no InterpreterPoolExecutor: that import is an ImportError
from concurrent.futures import InterpreterPoolExecutor

with InterpreterPoolExecutor() as pool:
    results = list(pool.map(cpu_heavy, chunks))
```

**When NOT to apply.** Dependencies that aren't subinterpreter- or
free-threading-compatible (many C extensions still aren't). Work needing
shared mutable state — inter-interpreter communication goes through
`interpreters.Queue` with serialization, so it's not a drop-in for
threads. On pre-3.14, use `ProcessPoolExecutor`.
