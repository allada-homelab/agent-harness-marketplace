---
type: Best-Practice Rule
title: Use `async def` for async I/O; use `def` for blocking sync I/O and offload CPU-bound work to a process/interpreter pool
description: Use `async def` for async I/O; use `def` for blocking sync I/O / GIL-releasing C extensions, and offload pure-Python CPU-bound work to a process or interpreter pool (`PY-040`/`PY-083`).
tags: [asyncio, concurrency, performance]
---

**What.** Declare a handler `async def` when it `await`s async I/O
(async DB driver, `httpx`, async cache) or performs fast in-memory work.
Use plain `def` when the body calls blocking synchronous I/O (or a C
extension that releases the GIL, such as Pillow or NumPy) — FastAPI runs
`def` handlers in AnyIO's threadpool so they don't block the loop. For
heavy **pure-Python CPU-bound** work, offload to a `ProcessPoolExecutor`
([PY-040](../../../python-best-practices/references/async/PY-040--asyncio-io-bound-only.md)),
`InterpreterPoolExecutor` on Python 3.14+
([PY-083](../../../python-best-practices/references/async/PY-083--interpreter-pool-executor.md)), or a
worker queue (`FAPI-043`) — not just `def`.

**Why.** Two distinct event-loop traps:

1. **Blocking I/O inside `async def` stalls every request.** Calling
   `requests.get(url)` or a sync `Session.execute()` inside `async def`
   freezes the entire event loop for the round-trip (see FAPI-070 and
   [PY-041](../../../python-best-practices/references/async/PY-041--blocking-io-in-async.md)).
2. **Threadpool `def` does not bypass the GIL for pure-Python CPU work.**
   Moving heavy Python computation into a `def` route still contends for
   the GIL against the event-loop thread, starving async request
   handling. Threads only help blocking I/O and GIL-releasing C
   extensions; true Python CPU parallelism needs separate processes
   ([PY-040](../../../python-best-practices/references/async/PY-040--asyncio-io-bound-only.md)) or
   subinterpreters
   ([PY-083](../../../python-best-practices/references/async/PY-083--interpreter-pool-executor.md)).

**How.**

```python
import asyncio
from starlette.concurrency import run_in_threadpool

# Async I/O → async def
@router.get("/users/{uid}")
async def get_user(uid: int) -> UserOut:
    return await repo.get(uid)                  # async DB

# Blocking sync I/O or GIL-releasing C extension → def (AnyIO threadpool)
@router.post("/thumbnail")
def make_thumbnail(image: bytes) -> bytes:
    return pillow_resize(image)                 # C extension releases GIL

# One-off blocking call inside async def
result = await run_in_threadpool(blocking_io_fn, arg)

# Pure-Python CPU-bound work → process/interpreter pool created in lifespan (PY-040 / PY-083)
@router.post("/analyze")
async def analyze(payload: DataIn, request: Request) -> Report:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(request.app.state.cpu_pool, crunch_python, payload)
```

**When NOT to apply.** Never block the event loop — the principle is
absolute. For trivial in-memory dependencies or routes with no I/O,
prefer `async def` so FastAPI skips the threadpool hop (FAPI-098).
