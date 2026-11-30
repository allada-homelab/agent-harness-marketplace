---
type: Best-Practice Rule
title: Keep trivial, in-memory dependencies `async def`, not `def`
description: Keep trivial, in-memory dependencies `async def`, not `def`, to avoid AnyIO threadpool dispatch overhead.
tags: [asyncio, performance]
---

**What.** Declare non-blocking dependencies — reading `request.state` or
`app.state`, returning cached `Settings`, decoding a JWT, checking a
shared bearer token with `hmac.compare_digest`, or assembling query
context — as `async def`, not `def`.

**Why.** FastAPI assumes any synchronous `def` dependency may block
and dispatches it to AnyIO's threadpool (`anyio.to_thread.run_sync`,
default 40 threads). Under concurrent load, even a 2-microsecond `def`
dependency (`get_settings`, `get_http`, `get_claims`) contends for a
worker thread and adds thread-scheduling latency to every request on an
otherwise pure-async route.

**How.**

```python
from fastapi import Request


# Good: runs directly on the event loop, zero threadpool overhead
async def get_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_current_claims(token: Annotated[str, Depends(oauth2_scheme)]) -> Claims:
    return decode_jwt(token)  # fast in-memory signature verification


# Bad: needlessly dispatches a trivial attribute read to AnyIO's threadpool
def get_settings_slow(request: Request) -> Settings:
    return request.app.state.settings
```

**When NOT to apply.** Dependencies that perform actual blocking I/O
(sync SQLAlchemy sessions, blocking `requests` calls, disk reads) or
expensive C-extension work that releases the GIL (Argon2 hashing,
FAPI-060) — keep those `def` or wrap the blocking call in
`run_in_threadpool` so they never stall the event loop (FAPI-040,
[PY-041](../../../python-best-practices/references/async/PY-041--blocking-io-in-async.md)).
