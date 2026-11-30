---
type: Best-Practice Rule
title: Never combine `allow_origins=["*"]` with `allow_credentials=True` in CORS
description: Never combine `allow_origins=["*"]` with `allow_credentials=True` in CORS, and remember `ServerErrorMiddleware` sits outside `CORSMiddleware` on 500s.
tags: [auth, network]
x-bp-when: deploy
---

**What.** `CORSMiddleware` must not pair `allow_origins=["*"]` with
`allow_credentials=True`. In production, list explicit origins (from
config), not a wildcard.

**Why.** The CORS spec forbids wildcard-origin plus credentials precisely
because it would let any website make authenticated cross-origin requests
with the victim's cookies — a CSRF vector. Browsers block the
combination, but some middleware silently emits the bad headers rather
than erroring, so the misconfiguration ships and "works" until a browser
rejects it (or an attacker exploits a misimplementation).

Also watch the **500 + CORS ordering footgun**: Starlette places
`ServerErrorMiddleware` *outside* all user middleware (FAPI-052),
including `CORSMiddleware`. When an unhandled exception produces a `500`,
the response bypasses `CORSMiddleware` and arrives without
`Access-Control-Allow-Origin`, causing browsers to report a misleading
CORS failure instead of HTTP 500. Handle expected domain errors cleanly
inside the app (API-003) and configure your edge proxy to add CORS
headers on `5xx` responses if browser clients need to read `500` bodies.

**How.**

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],   # explicit, from config
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
```

**When NOT to apply.** A genuinely public, unauthenticated, read-only API
can use `allow_origins=["*"]` — but only *without* `allow_credentials`,
since there are no credentials to protect.
