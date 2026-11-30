---
type: Best-Practice Rule
title: "`contextlib.aclosing` for async generators"
description: Wrap async generators in `contextlib.aclosing()` when iteration may break early — don't rely on GC to call `aclose()`.
tags: [asyncio, resource-limits]
x-bp-when: asyncio
---

**What.** When you might break out of an `async for` loop early
(or otherwise abandon an async generator mid-iteration), wrap the
generator in `contextlib.aclosing()`. Don't rely on GC to call
`aclose()`.

```python
from contextlib import aclosing

async with aclosing(stream_records()) as records:
    async for record in records:
        if done(record):
            break        # generator.aclose() is called on context exit
```

**Why.** An async generator's `finally` block may hold a real
resource:

```python
async def stream_records():
    conn = await db.connect()
    try:
        async for row in conn.stream("SELECT * FROM users"):
            yield row
    finally:
        await conn.close()    # critical — but when does this run?
```

If you abandon iteration mid-stream (`break`, `return`, an exception
in the consumer), the `finally` runs *eventually* — when garbage
collection finalizes the generator. But:

1. **GC timing is non-deterministic.** Days might pass; the
   connection is held the whole time.
2. **GC happens in an unpredictable context.** When CPython's
   refcount-based GC drops the generator, it may be after the event
   loop is torn down — at which point `await conn.close()` can't
   complete because there's no loop to run it on. The cleanup never
   actually happens; the connection leaks.

`aclosing()` guarantees `aclose()` is called when the `with` block
exits, in the right async context, deterministically.

**How.**

```python
from contextlib import aclosing

# Consumer side
async def find_admin():
    async with aclosing(stream_records()) as records:
        async for record in records:
            if record["role"] == "admin":
                return record   # aclose() runs cleanly here
    return None
```

For producers, design the generator with cleanup that *must* run:

```python
async def stream_records():
    conn = await db.connect()
    try:
        async for row in conn.stream("SELECT * FROM users"):
            yield row
    finally:
        await conn.close()
```

And consumers always wrap in `aclosing()`. This is structured
cleanup analogous to context managers for sync resources.

**When NOT to apply.** Generators that complete their iteration
naturally (no `break`/`return`/exception in the consumer) — the
generator runs to exhaustion, the `finally` runs at the StopAsyncIteration,
and `aclosing()` adds no value. The rule targets the case where
early termination is possible.
