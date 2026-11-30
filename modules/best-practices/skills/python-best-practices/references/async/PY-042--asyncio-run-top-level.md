---
type: Best-Practice Rule
title: "`asyncio.run()` at the top level only"
description: Call `asyncio.run()` once, at the top level; never nest it. Use `asyncio.Runner` for several top-level calls sharing one loop, and `asyncio.get_running_loop()` (PY-084) inside coroutines.
tags: [asyncio]
x-bp-when: asyncio
---

**What.** Call `asyncio.run(coro())` exactly once per program, at
the top level. Never nest `asyncio.run()` inside another async
context. Never use `nest_asyncio` outside Jupyter notebooks. And don't
reach for `asyncio.get_event_loop()` to obtain a loop — it raises
`RuntimeError` on Python 3.14+ when none is running; use
`asyncio.get_running_loop()` inside async code (see PY-084).

```python
# RIGHT
async def main():
    result = await fetch_data()
    print(result)

if __name__ == "__main__":
    asyncio.run(main())

# WRONG — nested run
async def some_handler():
    other_result = asyncio.run(other_async_fn())  # RuntimeError: asyncio.run() cannot be called from a running event loop
```

**Why.** `asyncio.run()` creates a new event loop and blocks the
calling thread until the coroutine finishes. The
[docs](https://docs.python.org/3/library/asyncio-runner.html#asyncio.run)
say it "should be used as a main entry point for asyncio programs,
and should ideally only be called once". Calling it when a loop
is already running raises `RuntimeError: asyncio.run() cannot be
called from a running event loop`.

The `nest_asyncio` antipattern: monkey-patches asyncio internals
globally to allow nesting. It exists for one legitimate reason —
Jupyter notebooks, which run their own event loop and need a way for
user cells to call `asyncio.run`. Outside notebooks, it's almost
always covering up an architectural problem ("we have an async
library but I want to call it from sync code at one specific
place"). The right fix is usually to make the calling code async too,
or to use `asyncio.run` at a higher level. (For replacing
`asyncio.get_event_loop()`, see PY-084.)

**How.**

```python
# Standard pattern
import asyncio

async def main() -> None:
    async with AsyncContext() as ctx:
        await do_stuff(ctx)

if __name__ == "__main__":
    asyncio.run(main())
```

A sync program that makes several top-level async calls that must
share one event loop and one `contextvars.Context` uses
`asyncio.Runner`, not repeated `asyncio.run()` calls (each of which
makes and closes a new loop):

```python
with asyncio.Runner() as runner:
    runner.run(connect())
    runner.run(serve())        # same loop, same context as connect()
```

To run a *new* loop in a thread (rare, but legitimate when bridging
sync and async code via threads):

```python
def thread_target():
    asyncio.run(async_function())     # OK — each thread has its own loop

thread = threading.Thread(target=thread_target)
thread.start()
```

**When NOT to apply.** Jupyter notebooks legitimately use
`nest_asyncio` to support `await` in cells. That's the only context
where it's defensible.
