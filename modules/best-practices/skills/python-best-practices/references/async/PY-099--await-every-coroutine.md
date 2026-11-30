---
type: Best-Practice Rule
title: Await or schedule every coroutine call; a bare call never runs
description: Await or schedule every coroutine call; a bare `f()` creates a coroutine that never runs and only warns `coroutine ... was never awaited`. Type checkers flag it (`reportUnusedCoroutine`, mypy `unused-coroutine`).
tags: [asyncio, error-handling]
x-bp-when: asyncio
---

**What.** A call to an `async def` function returns a coroutine
object; the body does not run. Every such call must be awaited
(`await f()`) or scheduled (`tg.create_task(f())` in a `TaskGroup`,
or `asyncio.create_task(f())` with a kept reference — PY-067). A
bare `f()` statement inside async code is always a bug.

**Why.** The asyncio docs say it plainly: "A coroutine object is
created but not awaited, so it *won't run at all*"
([docs](https://docs.python.org/3/library/asyncio-task.html#coroutine)).
Nothing raises. The only signal is a warning when the coroutine
object is garbage collected:

```
RuntimeWarning: coroutine 'f' was never awaited
```

The work silently never happens: the audit row is never written,
the cache is never invalidated. The mistake is easy to make when a
function changes from sync to async and an old call site is missed.
Debug mode (PY-041) adds the traceback of where the coroutine was
created
([docs](https://docs.python.org/3/library/asyncio-dev.html#asyncio-coroutine-not-scheduled)).

**How.**

```python
async def invalidate(key: str) -> None: ...

async def handler(key: str) -> None:
    invalidate(key)                    # WRONG — never runs
    await invalidate(key)              # RIGHT — runs now

    async with asyncio.TaskGroup() as tg:
        tg.create_task(invalidate(key))  # RIGHT — runs concurrently
```

A type checker catches it at the call site. basedpyright 1.40.2
reports `reportUnusedCoroutine` ("Result of async function call is
not used; use "await" or assign result to variable"); mypy 2.4.1
reports `error: Value of type "Coroutine[Any, Any, int]" must be
used  [unused-coroutine]`. Keep these checks on.

**When NOT to apply.** Code that builds a coroutine object to hand
to something else that runs it (`asyncio.run(main())`,
`loop.run_until_complete(coro)`, a list passed to `gather`) — that
object is consumed, not dropped. The rule targets coroutine objects
that nothing consumes.
