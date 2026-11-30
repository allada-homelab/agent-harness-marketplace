---
type: Best-Practice Rule
title: Use `asyncio.get_running_loop()`, never `asyncio.get_event_loop()`
description: Use `asyncio.get_running_loop()`, never `asyncio.get_event_loop()` — the latter raises `RuntimeError` on 3.14+ with no running loop.
tags: [asyncio, deprecation]
x-bp-when: asyncio
---

**What.** `asyncio.get_event_loop()` **raises `RuntimeError`** on Python
3.14+ when there is no running loop (it was a `DeprecationWarning` from
3.10). Inside async code use `asyncio.get_running_loop()`; from sync code
use `asyncio.run(main())`.

**Why.** Any code calling `get_event_loop()` outside a running loop
crashes outright on 3.14 — a hard regression for libraries and scripts
that used the old implicit-loop-creation behavior. `get_running_loop()`
errors loudly only when there genuinely is no loop (always a bug), and
`asyncio.run()` owns the loop lifecycle correctly from sync entry points.

**How.**

```python
# inside a coroutine
loop = asyncio.get_running_loop()
await loop.run_in_executor(pool, blocking_fn)

# sync entry point
asyncio.run(main())          # not get_event_loop().run_until_complete(...)
```

Grep for `get_event_loop()` when raising your floor to 3.14+.

**When NOT to apply.** No real exception — `get_event_loop()` is the
wrong call. The only legacy context is *inside* a running loop, where
`get_running_loop()` is strictly better anyway.
