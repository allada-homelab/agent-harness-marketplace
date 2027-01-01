---
type: Best-Practice Rule
title: "`anyio` for library code that must be runtime-agnostic"
description: Library code that must work on asyncio *and* Trio uses `anyio`; applications that own their runtime use `asyncio` directly.
tags: [asyncio, compatibility]
x-bp-when: asyncio
---

**What.** If you're writing a *library* that may be used in
applications running on either asyncio or Trio, write to `anyio`
rather than raw asyncio. anyio provides a single API that runs
unmodified on both backends.

For *application* code that owns its runtime choice — and that
choice is asyncio — use asyncio directly. The extra abstraction
isn't worth it if you're never switching backends.

```python
# Library code — anyio
import anyio

async def fetch_with_timeout(url: str) -> bytes:
    with anyio.fail_after(5.0):           # works on asyncio AND trio
        return await fetch(url)

# Application code — asyncio is fine
async def fetch_with_timeout(url: str) -> bytes:
    async with asyncio.timeout(5.0):       # asyncio-only
        return await fetch(url)
```

**Why.** Two real benefits to anyio:

1. **Runtime portability.** Trio has a meaningfully different
   programming model — structured concurrency was Trio's invention,
   later adopted by asyncio's TaskGroup. Some users prefer Trio for
   its stricter semantics. A library that only supports asyncio
   excludes them.
2. **Cancel scopes.** This is real but less obvious: anyio's
   cancellation semantics are noticeably better than asyncio's.
   Trio's "cancel scopes" model (which anyio inherits) is harder to
   deadlock-by-accident than asyncio's task cancellation.

(Context variables are *not* a reason: asyncio's `create_task`
already copies the current `contextvars.Context` into the new task
— see the [`create_task` docs](https://docs.python.org/3/library/asyncio-task.html#asyncio.create_task).)

For applications, neither matters much: you control the
runtime, and you can learn asyncio's cancellation. So application code uses asyncio. Libraries
use anyio.

**How.**

```python
# Library — anyio
import anyio

async def parallel_fetch(urls: list[str]) -> list[bytes]:
    results: list[bytes] = [b""] * len(urls)
    async with anyio.create_task_group() as tg:
        async def fetch_one(idx: int, u: str) -> None:
            results[idx] = await http_get(u)

        for i, url in enumerate(urls):
            tg.start_soon(fetch_one, i, url)
    return results

# Run from main — pick backend at the top level
anyio.run(parallel_fetch, ["http://a", "http://b"], backend="asyncio")
# or: backend="trio"
```

In a `pytest`-anyio test setup:

```python
import pytest

@pytest.fixture(params=["asyncio", "trio"])
def anyio_backend(request):
    return request.param

@pytest.mark.anyio
async def test_my_lib():
    result = await my_lib.fetch("http://example.com")
    assert result.status == 200
```

This matrix runs every test against both backends — catching
"works on asyncio, broken on Trio" regressions automatically.

**When NOT to apply.** Application code that has no need to run on
Trio. The abstraction layer is real cost (one more dependency, a
slightly different API to learn). For apps: asyncio.
