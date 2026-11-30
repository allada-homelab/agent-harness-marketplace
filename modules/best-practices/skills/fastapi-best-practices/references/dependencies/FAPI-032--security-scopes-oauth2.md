---
type: Best-Practice Rule
title: Use `Security(fn, scopes=[...])` (not `Depends`) for OAuth2 scope-bearing auth
description: Use `Security(fn, scopes=[...])` (not `Depends`) for OAuth2 scope-bearing auth.
tags: [auth, permissions]
x-bp-when: auth
---

**What.** When a route requires specific OAuth2 scopes, declare the auth
dependency with `Security(get_current_user, scopes=["items:write"])`
rather than `Depends(get_current_user)`. `Security` is `Depends` plus
scope metadata wired into the OpenAPI schema.

**Why.** `Depends` on a scope-aware function leaves the required scopes
undeclared in OpenAPI. Swagger UI then doesn't know which scopes to
request in the auth flow, and generated clients can't see the scope
requirement — the authorization UX silently breaks even though the
server-side check works. `Security(..., scopes=...)` propagates the
requirement into the spec's security definitions.

**How.**

```python
from fastapi import Security

@router.post("/items/")
async def create_item(
    user: Annotated[User, Security(get_current_user, scopes=["items:write"])],
) -> ItemOut:
    ...
```

`SecurityScopes` inside `get_current_user` lets you read and enforce the
declared scopes.

**When NOT to apply.** Auth dependencies that don't use OAuth2 scopes (a
plain API-key check, a boolean "is logged in" gate) — plain `Depends` is
correct there; `Security` only earns its place when scopes are involved.
