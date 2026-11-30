---
type: Best-Practice Rule
title: "`asyncio` for I/O-bound concurrency only"
description: "`asyncio` for I/O-bound concurrency only; CPU-bound work goes to `ProcessPoolExecutor` or `concurrent.futures.InterpreterPoolExecutor` (PY-083) managed inside app lifespan, not at import time."
tags: [asyncio, concurrency]
x-bp-when: asyncio
---

**What.** Use `asyncio` (or anyio) for I/O-bound work: network
calls, disk I/O, subprocess waits, anything that blocks on
*external* state. CPU-bound work belongs in `ProcessPoolExecutor`,
not coroutines. (On Python 3.14+, `concurrent.futures.InterpreterPoolExecutor`
is a lighter alternative for pure-Python CPU-bound work — see PY-083.)

**Why.** asyncio achieves concurrency by yielding control at
`await` points. A coroutine that *doesn't yield* — because it's
doing CPU work in a tight loop — blocks the entire event loop.
Every other task starves until that one coroutine returns.

Concrete failure: an async HTTP server with one handler that does
`json.loads(50_MB_payload)`. The `loads()` call takes 800ms; for
those 800ms, no other request is processed, no timeout fires, no
healthcheck responds. Server appears hung. Same for any heavy
computation: tokenization, image processing, numpy math.

The runtime gives no warning. The handler just runs and the event
loop stalls.

**How.** Own the executor inside a context manager or application lifespan
(never construct a `ProcessPoolExecutor` at module import time — PY-006 —
which spawns workers on import and breaks `spawn` start methods):

```python
import asyncio
from concurrent.futures import ProcessPoolExecutor

async def handle_upload(
    data: bytes,
    executor: ProcessPoolExecutor,
) -> dict[str, object]:
    # I/O — fine in async
    await save_to_blob_storage(data)

    # CPU — offload to a worker process
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(executor, process_image, data)

async def main(payload: bytes) -> None:
    with ProcessPoolExecutor(max_workers=4) as executor:
        await handle_upload(payload, executor)
```

For threads (not processes — for I/O-bound C extensions that release the GIL),
own a bounded `ThreadPoolExecutor` in the same lifecycle scope, or use
`asyncio.to_thread()` (3.9+) for occasional calls:

```python
import asyncio
from concurrent.futures import ThreadPoolExecutor

async def query_legacy_db(sql: str, pool: ThreadPoolExecutor) -> list[tuple[object, ...]]:
    loop = asyncio.get_running_loop()
    # legacy_driver.execute is sync but releases the GIL in its C extension
    return await loop.run_in_executor(pool, legacy_driver.execute, sql)

# Shortcut using the loop's default thread pool:
result = await asyncio.to_thread(blocking_function, arg1, arg2)
```

**When NOT to apply.** Lightweight CPU work (<10ms) is fine inline
— the cost of marshalling to another process is higher than the
work itself. Use `run_in_executor` when the work is genuinely long.
