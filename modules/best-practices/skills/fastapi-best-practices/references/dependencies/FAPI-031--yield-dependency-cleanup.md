---
type: Best-Practice Rule
title: Wrap `yield` dependencies in `try/finally` so cleanup runs on error
description: Wrap `yield` dependencies in `try/finally` (and `rollback()` on error for DB sessions) so cleanup runs on failure.
tags: [error-handling, sql]
generated: {by: "process:defect-fix", at: "2026-12-21T04:34:47.869474Z"}
---

**What.** Any dependency that acquires a resource (DB session, file
handle, HTTP client) must `yield` it and release it in a `finally` block —
never rely on reaching a bare cleanup line after the `yield`.

**Why.** When a path operation raises (an `HTTPException`, a validation
error, anything), FastAPI resumes the dependency *after* the `yield` — but
a bare `await session.close()` sitting after the `yield`, not in a
`finally`, is skipped if the exception propagates through it. The
connection leaks back to the pool and never returns; under load the pool
exhausts and the service wedges.

**How.**

```python
from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
```

Use `async with session_factory() as session:` (FAPI-071, PG-018) so
the context manager guarantees `close()` even on `CancelledError`, and
roll back explicitly on error when the handler didn't wrap writes in
`async with session.begin():`.

Caveat on raising `HTTPException` *after* `yield`: with the default
`scope="request"`, post-yield teardown runs *after* response headers are
already sent, so raising `HTTPException` there cannot turn a `200` into
a `4xx`/`5xx`. Use `Depends(fn, scope="function")` (FAPI-095) when
teardown must finish (or fail cleanly) before the response is sent.

**When NOT to apply.** Dependencies that don't own a resource (a function
returning a computed value with nothing to release) don't need
`try/finally` — there's nothing to clean up.
