---
type: Best-Practice Rule
title: Declare shared auth/validation dependencies on the `APIRouter`, not per route
description: Declare shared auth/validation dependencies on the `APIRouter`, not per route.
tags: [auth, input-validation]
---

**What.** Dependencies common to every route in a router — auth gates,
tenant resolution, shared header validation — belong in
`APIRouter(dependencies=[Depends(verify_token)])`, not repeated in each
`@router.get(...)` decorator.

**Why.** Per-route repetition is exhaustive only by vigilance: the day
someone adds a route and forgets the `dependencies=[...]` line, that
route is a silent authorization hole. Declaring the dependency on the
router is exhaustive *by construction* — new routes inherit it
automatically, and the gap can't be introduced by omission.

**How.**

```python
router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(get_current_superuser)],
)

@router.get("/stats")          # inherits the superuser gate
async def stats() -> Stats: ...
```

Per-route dependencies still stack on top when a single route needs
more.

**When NOT to apply.** When only *some* routes in the router share the
dependency — putting it on the router would over-apply it. Group those
routes into their own sub-router, or attach the dependency per route.
