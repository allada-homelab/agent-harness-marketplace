---
type: Best-Practice Rule
title: Keep strong refs to `create_task` results; or the task vanishes
description: Keep a strong reference (`set[asyncio.Task[object]]`) to fire-and-forget `asyncio.create_task` and `asyncio.shield()` tasks, retrieving exceptions in the done-callback; prefer `TaskGroup` or durable queues (`FAPI-043`).
tags: [asyncio, memory]
x-bp-when: asyncio
---

**What.** When you fire off a task with `asyncio.create_task(...)`
and don't `await` it, the only thing keeping that task alive is a
strong reference. Lose the reference and the garbage collector can
finalize the task mid-flight. The same applies to a task passed to
`asyncio.shield()`: save a reference to it as well
([docs](https://docs.python.org/3/library/asyncio-task.html#asyncio.shield)).

Prefer `asyncio.TaskGroup` (PY-043), which holds a strong reference
to each task, awaits them, and propagates their exceptions. When the
task must outlive the current scope, use the "background tasks set"
pattern from the
[asyncio docs](https://docs.python.org/3/library/asyncio-task.html#asyncio.create_task),
and retrieve each task's exception in the done-callback:

```python
import asyncio
import logging
from collections.abc import Coroutine

log = logging.getLogger(__name__)
background_tasks: set[asyncio.Task[object]] = set()

def _done(task: asyncio.Task[object]) -> None:
    background_tasks.discard(task)
    if not task.cancelled() and (exc := task.exception()) is not None:
        log.error("background task failed", exc_info=exc)

def fire_and_forget(coro: Coroutine[object, object, object]) -> asyncio.Task[object]:
    task = asyncio.create_task(coro)
    background_tasks.add(task)
    task.add_done_callback(_done)
    return task
```

**Why.** asyncio's event loop only holds **weak references** to the
tasks it tracks. If the only Python-side reference to a task is a
local variable that goes out of scope, GC can collect the task
object before it runs to completion. The coroutine stops mid-await;
no `CancelledError` is raised in the coroutine and no exception
reaches your code. The only signal is a `Task was destroyed but it
is pending!` line from the `asyncio` logger, emitted whenever GC
happens to run. The work just doesn't happen.

The set pattern by itself fixes GC but never awaits its tasks. The
docs note that if one fails, "its exception is never retrieved and
asyncio logs a 'Task exception was never retrieved' message when the
task is garbage collected" — too late, and nothing in your code sees
it. That is why the done-callback above calls `task.exception()`.

This is [CPython issue #117379](https://github.com/python/cpython/issues/117379)
and is explicitly called out in the `asyncio.create_task` docs:
"Save a reference to the result of this function, to avoid a task
disappearing mid-execution."

The classic failure mode:

```python
# BROKEN — fire-and-forget that may never finish
async def handler(req):
    asyncio.create_task(audit_log(req))    # no ref held
    return await respond(req)
```

The local `task` (returned by `create_task`) is never assigned;
nothing keeps it alive. Under load, some fraction of `audit_log`
calls will GC mid-await and the audit record will silently never
land. You discover this by noticing the audit log is missing rows.

The done-callback is also the cleanup hook: when the task finishes,
it removes itself from the set so the set doesn't grow unbounded.

**How.**

```python
import asyncio
import logging
from collections.abc import Coroutine

log = logging.getLogger(__name__)

class Service:
    def __init__(self) -> None:
        self._background: set[asyncio.Task[object]] = set()

    def _done(self, task: asyncio.Task[object]) -> None:
        self._background.discard(task)
        if not task.cancelled() and (exc := task.exception()) is not None:
            log.error("background task failed", exc_info=exc)

    def spawn(self, coro: Coroutine[object, object, object]) -> asyncio.Task[object]:
        task = asyncio.create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._done)
        return task

    async def handle(self, req: Request) -> Response:
        # audit_log runs concurrently; we don't await it
        self.spawn(audit_log(req))
        return await respond(req)

    async def shutdown(self) -> None:
        # Wait for all background work to finish before exit; the
        # done-callback has already logged each failure
        if self._background:
            await asyncio.wait(self._background)
```

If the work is *important* — must complete before the response is
sent, or its failure should propagate — don't fire-and-forget at
all. Use `await` directly, or put it in an `asyncio.TaskGroup`
(PY-043) so failures surface as an `ExceptionGroup`. In FastAPI
services, prefer `BackgroundTasks` for short post-response work or a
durable task queue when work must survive process restarts — see
[FAPI-043](../../../fastapi-best-practices/references/path-operations/FAPI-043--background-tasks-limits.md).

**When NOT to apply.** When you `await` the task before its
reference goes out of scope, the rule is moot — the `await`
guarantees the task lives until it completes. The rule targets
genuine fire-and-forget paths.
