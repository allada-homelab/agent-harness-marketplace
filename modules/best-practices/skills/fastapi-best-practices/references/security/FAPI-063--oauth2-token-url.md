---
type: Best-Practice Rule
title: Point `OAuth2PasswordBearer(tokenUrl=...)` at the real token endpoint path
description: Point `OAuth2PasswordBearer(tokenUrl=...)` at the real token endpoint path.
tags: [auth]
x-bp-when: auth
---

**What.** The `tokenUrl` passed to `OAuth2PasswordBearer` must match the
path of your actual token-issuing endpoint (relative to the app root),
including any prefix the app is mounted under.

**Why.** `tokenUrl` is what Swagger UI's "Authorize" button and generated
SDK clients use to discover where to send credentials. A wrong value
(`tokenUrl="token"` when the endpoint is at `/api/v1/token`) makes the
interactive auth flow POST to the wrong path and 404 — the API works but
nobody can log in through the docs.

**How.**

```python
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/token")

@router.post("/api/v1/token")
async def login(form: Annotated[OAuth2PasswordRequestForm, Depends()]) -> Token:
    ...
```

Behind a proxy prefix, prefer setting `root_path` (FAPI-091) and a
relative `tokenUrl` so the two stay in sync.

**When NOT to apply.** No exception — if you use `OAuth2PasswordBearer`,
`tokenUrl` has to point at the real endpoint. The only variation is
whether you express it as an absolute path or rely on `root_path`.
