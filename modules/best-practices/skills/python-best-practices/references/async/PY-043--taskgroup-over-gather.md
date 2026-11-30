---
type: Best-Practice Rule
title: "`TaskGroup` over `gather`; re-raise `CancelledError`"
description: Prefer `asyncio.TaskGroup` (3.11+) over `asyncio.gather`, which does not cancel siblings on failure; bound fan-out with a semaphore (PY-128) and re-raise `CancelledError`.
tags: [asyncio, cancellation, error-handling]
x-bp-when: asyncio
---

**What.** Two related rules:

1. **For running concurrent tasks, prefer `asyncio.TaskGroup`
   (Python 3.11+) over `asyncio.gather()`.** TaskGroup provides
   structured concurrency: any task failure cancels the others and
   raises an `ExceptionGroup` containing all failures.
2. **Do cleanup in `try/finally`, not by catching `CancelledError`.**
   If you do catch `CancelledError`, re-raise it after cleanup.
   Swallowing it breaks `TaskGroup` and `asyncio.timeout()`, which
   are both built on cancellation. In the rare case where you truly
   must suppress it, also call `asyncio.current_task().uncancel()` to
   remove the cancellation state; otherwise never call `uncancel()`.

```python
# RIGHT — TaskGroup (3.11+)
async def fetch_all():
    async with asyncio.TaskGroup() as tg:
        task1 = tg.create_task(fetch(url1))
        task2 = tg.create_task(fetch(url2))
    # Both tasks done here; any exception is re-raised as ExceptionGroup

# RIGHT — cleanup in finally; cancellation propagates by itself
async def worker():
    try:
        await asyncio.sleep(3600)
    finally:
        await cleanup()

# ALSO RIGHT — if you must catch it, re-raise
async def worker():
    try:
        await asyncio.sleep(3600)
    except asyncio.CancelledError:
        await cleanup()
        raise        # critical — propagate cancellation
```

**Why.** Two failure modes:

1. **`gather` does not cancel the other awaitables on failure.** With
   the default `return_exceptions=False`, `asyncio.gather(*aws)`
   propagates the first exception immediately to the awaiting task,
   but the other awaitables "won't be cancelled and will continue to
   run" ([docs](https://docs.python.org/3/library/asyncio-task.html#asyncio.gather)).
   Their later failures are never seen by the caller, and their work
   continues after the caller has moved on. With
   `return_exceptions=True`, exceptions become values in the result
   list, but it's easy to forget to check them. TaskGroup cancels the
   remaining tasks on the first failure and raises an
   `ExceptionGroup` with *all* failures.
2. **Suppressing `CancelledError` breaks the parent.** When a
   TaskGroup task is cancelled (because a sibling failed), it
   receives `CancelledError`. If your code catches it and doesn't
   re-raise, the task appears to have completed normally — TaskGroup
   thinks all is well. Then the *parent's* `__aexit__` raises the
   sibling's exception, but the task that was supposed to clean up
   never did, and there's no signal of what went wrong.

The [docs](https://docs.python.org/3/library/asyncio-task.html#task-cancellation)
say so directly: use `try/finally` for clean-up; a caught
`CancelledError` "should generally be propagated when clean-up is
complete"; `TaskGroup` and `asyncio.timeout()` "might misbehave if a
coroutine swallows" it.

**How.**

```python
import asyncio

# TaskGroup with structured concurrency (for large or untrusted `urls`,
# bound concurrency with a semaphore — see PY-128)
async def fetch_all(urls: list[str]) -> list[Response]:
    async with asyncio.TaskGroup() as tg:
        tasks = [tg.create_task(fetch(url)) for url in urls]
    # After exiting the TaskGroup, all tasks are done or all are cancelled
    return [t.result() for t in tasks]

# Cancellation handling in a long-running task
async def background_worker(queue: asyncio.Queue):
    try:
        while True:
            item = await queue.get()
            try:
                await process(item)
            finally:
                queue.task_done()
    except asyncio.CancelledError:
        # Cleanup on cancellation
        await flush_pending()
        raise   # propagate; don't swallow

# gather is still right for "run everything, collect results including failures"
results = await asyncio.gather(
    fetch(url1),
    fetch(url2),
    fetch(url3),
    return_exceptions=True,   # explicit: each result is either a value or an Exception
)
for r in results:
    if isinstance(r, Exception):
        handle_failure(r)
```

**When NOT to apply.** Three cases:

1. **Python <3.11** — TaskGroup isn't available. Use `gather` with `return_exceptions=True`.
2. **You explicitly want partial-failure semantics.** Sometimes "run all 100 webhook deliveries; some will fail; that's fine" is the design. `gather(..., return_exceptions=True)` plus handling each result is the right tool.
3. **Fire-and-forget tasks that shouldn't cancel siblings.** Different shape entirely — use `asyncio.create_task()` and hold a reference to prevent GC (see the `Set[Task]` pattern in the asyncio docs).
