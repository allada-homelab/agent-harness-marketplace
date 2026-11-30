---
type: Best-Practice Rule
title: Set `prefix`/`tags` at `include_router()` for routers reused across apps
description: Set `prefix`/`tags` at `include_router()` for routers reused across apps.
tags: [configuration]
---

**What.** When a router is included in more than one app (an internal SDK
router mounted by two services at different URLs), pass `prefix=`, `tags=`,
and shared `dependencies=` to `app.include_router()` rather than baking
them into the `APIRouter(...)` constructor.

**Why.** A hardcoded `prefix="/users"` in the constructor makes the
router non-reusable at a different mount point. The `include_router`
parameters extend the router's own values, so leaving them off the
constructor keeps the router environment-agnostic and lets each host app
decide where it lives.

**How.**

```python
# shared library: routers/admin.py
router = APIRouter()            # no prefix/tags baked in

# service A
app.include_router(admin.router, prefix="/internal/admin", tags=["admin"])
# service B
app.include_router(admin.router, prefix="/v2/admin", tags=["admin"])
```

**When NOT to apply.** A router used by exactly one app — keep `prefix`
and `tags` on the constructor (FAPI-001), it reads better co-located with
the routes.
