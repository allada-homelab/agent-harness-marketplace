---
type: Best-Practice Rule
title: Catch `TaskGroup` failures with `except*`, not `except`
description: Catch `TaskGroup` failures with `except*` (`except ValueError:` never matches the wrapping `ExceptionGroup`, even for one failed task); no `return`/`break`/`continue` inside `except*`, and one `try` can't mix `except` and `except*`.
tags: [asyncio, error-handling]
x-bp-when: asyncio
---

**What.** A `TaskGroup` never re-raises a child's exception itself: it
raises an `ExceptionGroup` (`BaseExceptionGroup` for non-`Exception`
errors), even when exactly one task failed. Handle specific failures with
`except* ConnectionError as eg:` (`eg.exceptions` holds the matches);
handle everything at a boundary with `except Exception`.

**Why.** `except ConnectionError:` around the `async with` never matches,
so a retry or fallback written for the pre-3.11 shape is silently
skipped and the group escapes to the caller. On 3.11 and 3.14 a loop
`try: await attempt() / except ConnectionError: retry` raised the
`ExceptionGroup` on the first failure instead of retrying. The docs: "If
the exception raised from the try block is not an exception group and
its type matches one of the except* clauses, it is caught and wrapped",
so one `except*` also still handles a plain exception.

**How.**

```python
import asyncio

async def attempt() -> None:
    async with asyncio.TaskGroup() as tg:
        tg.create_task(fetch(url1))
        tg.create_task(fetch(url2))

async def with_retry() -> None:
    for _ in range(3):
        failed = False
        try:
            await attempt()
        except* ConnectionError:
            failed = True          # `return`/`break`/`continue` are a SyntaxError here
        if not failed:
            return
    raise RuntimeError("giving up")
```

Unmatched exceptions propagate on in a smaller group, so list every type
you can handle. A `try` can have `except` or `except*`, not both.

**When NOT to apply.** A top-level boundary that only logs or maps every
failure to one error (`except Exception`, FAPI-052) needs no `except*`.
`gather` without `TaskGroup` raises the first exception unwrapped, so
plain `except` is right there (PY-043).
