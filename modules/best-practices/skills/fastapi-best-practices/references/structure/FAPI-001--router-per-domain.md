---
type: Best-Practice Rule
title: One `APIRouter` per domain, collected in `routers/`
description: One `APIRouter` per domain, collected in `routers/`.
tags: [documentation]
---

**What.** Each domain (users, items, orders) gets its own
`routers/<domain>.py` exposing a module-level
`router = APIRouter(prefix="/<domain>", tags=["<domain>"])`. `app/main.py`
only constructs the `FastAPI()` app and calls `app.include_router(...)`.

**Why.** A monolithic `main.py` holding hundreds of path operations
becomes unsearchable and turns every feature branch into a merge
conflict on one file. An `APIRouter` is functionally equivalent to the
full app for path operations — there is no runtime cost to splitting, so
the only thing a flat layout buys you is the merge pain.

**How.**

```python
# app/routers/users.py
from fastapi import APIRouter

router = APIRouter(prefix="/users", tags=["users"])

@router.get("/{user_id}")
async def get_user(user_id: int) -> UserOut:
    ...

# app/main.py
from fastapi import FastAPI
from app.routers import users, items

app = FastAPI()
app.include_router(users.router)
app.include_router(items.router)
```

**When NOT to apply.** A genuinely tiny service (a handful of routes, one
author) can keep everything in `main.py` — the split earns its keep once
there are multiple domains or contributors. Don't pre-split a 20-line
app into ten files.
