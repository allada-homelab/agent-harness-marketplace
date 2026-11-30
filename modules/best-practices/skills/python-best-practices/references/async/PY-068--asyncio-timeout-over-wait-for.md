---
type: Best-Practice Rule
title: Prefer `asyncio.timeout()` (3.11+) over `asyncio.wait_for`
description: Prefer `async with asyncio.timeout(N):` (3.11+) for block-level timeouts (`wait_for` uses it internally since 3.12) and catch `TimeoutError` outside the block. `asyncio.wait(timeout=)` and `as_completed(timeout=)` leave unfinished tasks running, so cancel them yourself.
tags: [asyncio, timeouts, cancellation]
x-bp-when: asyncio
---

**What.** For applying a timeout to a *block* of async code, use
`asyncio.timeout()` (Python 3.11+) as an async context manager.
Reserve `asyncio.wait_for()` for the narrow case of timing out a
single coroutine and wanting its return value back.

```python
# RIGHT — block-level timeout
import asyncio

async def fetch_with_deadline(url: str) -> bytes:
    async with asyncio.timeout(5.0):
        resp = await http.get(url)
        body = await resp.read()
        return body
```

vs. the older spelling:

```python
# Older — wraps a single coroutine
async def fetch_with_deadline(url: str) -> bytes:
    return await asyncio.wait_for(fetch(url), timeout=5.0)
```

**Why.** Since Python 3.12, `wait_for` is itself implemented with
`asyncio.timeout()`, and a coroutine passed to it "is no longer
wrapped in a Task"
([docs](https://docs.python.org/3/library/asyncio-task.html#asyncio.wait_for)).
Both cancel the *current* task. The difference is scope:

1. **Block vs expression.** `timeout()` bounds a region of several awaits, so one deadline covers the whole operation (connect, send, read). With `wait_for`, you must pack the region into one coroutine first.
2. **Reschedulable.** The context manager exposes `cm.reschedule(new_deadline)` for adjusting the deadline mid-block — useful for "keep-alive-while-progress-is-happening" patterns:

   ```python
   async with asyncio.timeout(10) as cm:
       async for chunk in stream:
           await process(chunk)
           cm.reschedule(asyncio.get_running_loop().time() + 10)  # reset on progress
   ```

Catch the `TimeoutError` *outside* the `async with` block. The
context manager is what converts the cancellation into
`TimeoutError`, so a `try`/`except TimeoutError` inside the block
never sees it.

`asyncio.wait(aws, timeout=...)` and `asyncio.as_completed(aws,
timeout=...)` are different: neither cancels what is still running
when the timeout occurs. `wait` does not raise; it returns the
unfinished tasks in its `pending` set. `as_completed` raises
`TimeoutError` but leaves the remaining tasks running. Cancel the
leftovers explicitly, or use `timeout()` around a `TaskGroup`:

```python
done, pending = await asyncio.wait(tasks, timeout=5.0)
for t in pending:
    t.cancel()      # otherwise they keep running after you return
```

`wait_for` remains the right tool when you specifically want **the
return value of one coroutine, bounded by a timeout**:

```python
result: bytes = await asyncio.wait_for(fetch(url), timeout=5.0)
```

The shape difference: `timeout()` is "bound this region"; `wait_for`
is "bound this expression."

**Important caveat — both forms only fire at `await` points.**
Neither can interrupt synchronous CPU work. A 5-second `timeout()`
block wrapping `json.loads(huge_payload)` will not fire until the
load completes; the loop is stalled and no cancellation can be
delivered. This is the same failure mode as PY-040 — CPU work
belongs in `run_in_executor`.

**How.**

```python
import asyncio

# Simple block timeout
async def fetch_with_deadline(url: str) -> bytes:
    async with asyncio.timeout(5.0):
        return await fetch(url)

# Catching the timeout
async def fetch_or_default(url: str) -> bytes:
    try:
        async with asyncio.timeout(5.0):
            return await fetch(url)
    except TimeoutError:               # caught outside the block; 3.11+ builtin
        return b""

# Timeout against an absolute deadline (instead of "from now")
deadline = asyncio.get_running_loop().time() + 30
async with asyncio.timeout_at(deadline):
    await do_long_work()

# Reschedule the deadline as progress is observed
async with asyncio.timeout(10) as cm:
    async for chunk in stream:
        await process(chunk)
        cm.reschedule(asyncio.get_running_loop().time() + 10)
```

**When NOT to apply.** Python < 3.11: `asyncio.timeout()` doesn't
exist. Use `wait_for` or `anyio.fail_after` (which back-ports the
same shape and works on 3.10). When you want one coroutine's return
value bounded by a timeout, `wait_for` is equally correct.
