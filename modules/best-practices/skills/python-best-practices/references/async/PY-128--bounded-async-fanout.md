---
type: Best-Practice Rule
title: Bound async fan-out with `asyncio.Semaphore` or `anyio.CapacityLimiter`
description: Bound async fan-out with `asyncio.Semaphore` (or `anyio.CapacityLimiter`) instead of launching unbounded tasks over dynamic collections.
tags: [asyncio, concurrency, resource-limits]
x-bp-when: asyncio
---

**What.** Whenever an async loop fans out tasks over a dynamically sized or
large input collection (URLs, DB records, queue items), cap in-flight
concurrency with an `asyncio.Semaphore(N)` (or `anyio.CapacityLimiter(N)` in
anyio libraries) — or process items through a fixed worker pool reading from
a bounded `asyncio.Queue(maxsize=...)`. Never launch unbounded
`[tg.create_task(...) for item in items]` over arbitrary-length input.

**Why.** Unbounded fan-out looks clean in small tests (`len(urls) == 5`) and
melts down in production (`len(urls) == 10_000`):

1. **Socket and file-descriptor exhaustion.** Launching thousands of concurrent
   HTTP or DB calls trips `OSError: [Errno 24] Too many open files` (`ulimit -n`)
   or saturates connection pools until requests time out waiting for a slot.
2. **Memory spikes.** Creating 100,000 coroutine + `Task` objects upfront buffers
   all payloads and stack frames in RAM simultaneously.
3. **Downstream overload.** Bursting every request at once triggers HTTP 429 rate
   limits or cascading timeouts against upstream APIs and databases.

**How.**

```python
import asyncio
import httpx

async def fetch_all(
    client: httpx.AsyncClient,
    urls: list[str],
    *,
    max_concurrency: int = 16,
) -> list[bytes]:
    sem = asyncio.Semaphore(max_concurrency)

    async def _one(url: str) -> bytes:
        async with sem:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.content

    async with asyncio.TaskGroup() as tg:
        tasks = [tg.create_task(_one(url)) for url in urls]
    return [t.result() for t in tasks]
```

For very large or streaming inputs (tens of thousands of items), use a bounded
`asyncio.Queue(maxsize=max_concurrency * 2)` and a fixed number of worker tasks
instead of materializing one `Task` per item upfront. In anyio library code
(PY-045), use `limiter = anyio.CapacityLimiter(max_concurrency)` with
`async with limiter:`.

**When NOT to apply.** Fixed, small fan-out (e.g., 2–5 statically known
concurrent calls such as fetching a user profile and permissions in parallel),
where the concurrency bound is already structural and a semaphore adds pure
noise.
