---
type: Best-Practice Rule
title: Cross into the event loop from other threads only via the `*_threadsafe` APIs
description: Code in another OS thread enters the event loop only through `loop.call_soon_threadsafe` and `asyncio.run_coroutine_threadsafe(coro, loop)`, never through `call_soon`/`create_task` or a direct call on an asyncio `Queue`/`Event`/`Future`.
tags: [asyncio, concurrency]
x-bp-when: asyncio
---

**What.** Code that runs in another OS thread (a thread-pool worker,
a callback from a sync library) never calls `loop.call_soon`,
`asyncio.create_task`, or methods of an asyncio `Queue`, `Event` or
`Future` directly. It schedules callbacks with
`loop.call_soon_threadsafe(...)` and submits coroutines with
`asyncio.run_coroutine_threadsafe(coro, loop)`, which returns a
`concurrent.futures.Future`. Capture the loop with
`asyncio.get_running_loop()` in the loop's thread and pass it to the
worker.

**Why.** "Almost all asyncio objects are not thread safe"
([docs](https://docs.python.org/3/library/asyncio-dev.html#asyncio-multithreading)).
A plain `loop.call_soon` from another thread does not wake the
loop, so the callback can sit unrun until some other event arrives
(on 3.15.2, a callback scheduled this way while the loop slept on a
2-second timer ran only after those 2 seconds), or it races with the
loop's own bookkeeping. Only debug mode
(PY-041) checks the thread; on 3.15.2 under `debug=True` it raises
`RuntimeError: Non-thread-safe operation invoked on an event loop
other than the current one`. In production mode nothing checks, so
the bug ships.

**How.**

```python
import asyncio

async def notify(msg: str) -> str:
    return f"handled {msg}"

def worker(loop: asyncio.AbstractEventLoop, queue: asyncio.Queue[str]) -> None:
    # runs in a thread
    loop.call_soon_threadsafe(queue.put_nowait, "tick")          # callback
    fut = asyncio.run_coroutine_threadsafe(notify("done"), loop)  # coroutine
    print(fut.result(timeout=5))     # concurrent.futures.Future — blocks this thread only

async def main() -> None:
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[str] = asyncio.Queue()
    await asyncio.to_thread(worker, loop, queue)
    print(await queue.get())

asyncio.run(main())
```

**When NOT to apply.** Code that runs in the loop's own thread
(coroutines, callbacks the loop invokes) uses the ordinary APIs —
the `*_threadsafe` variants are only needed across a thread boundary.
Thread-safe primitives that are not asyncio objects
(`queue.Queue`, `threading.Event`) need no bridge from the worker
side.
