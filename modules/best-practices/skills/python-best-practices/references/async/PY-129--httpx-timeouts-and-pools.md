---
type: Best-Practice Rule
title: Set explicit outbound HTTP timeouts and reuse `httpx.AsyncClient` pools
description: Always set explicit timeouts on outbound HTTP/network calls and reuse a pooled `httpx.AsyncClient` / `Client` across requests.
tags: [timeouts, network, performance]
---

**What.** Always pass an explicit timeout on outbound HTTP clients and
requests (`httpx.Timeout(...)`, `requests.get(..., timeout=...)`,
`urllib.request.urlopen(..., timeout=...)`), and create one shared
`httpx.AsyncClient` (or `httpx.Client` / `requests.Session`) per application
lifecycle instead of instantiating a new client per request.

**Why.** Two production failure modes:

1. **Missing or unbounded timeouts hang workers forever.** `requests` and
   `urllib` default to *no timeout* (`timeout=None`); an unresponsive upstream
   holds a thread or coroutine open indefinitely until the worker pool is
   exhausted. `httpx` defaults to a flat 5 s timeout, which is often either too
   short for slow uploads/streaming or too loose on connect vs read; setting
   `httpx.Timeout(connect=5.0, read=15.0, write=10.0, pool=5.0)` makes each
   phase explicit.
2. **Per-request clients destroy connection pooling.** Opening `async with
   httpx.AsyncClient() as client:` inside every handler pays a fresh TCP
   handshake, TLS negotiation, and DNS lookup on every call, leaks ephemeral
   ports into `TIME_WAIT` under load, and disables HTTP/2 multiplexing.

**How.**

```python
import httpx

TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=10.0, pool=5.0)
LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=20)

async def main() -> None:
    async with httpx.AsyncClient(
        base_url="https://api.example.com",
        timeout=TIMEOUT,
        limits=LIMITS,
    ) as client:
        # Pass `client` into services/handlers (or store on app.state in FastAPI lifespan)
        resp = await client.get("/v1/items")
        resp.raise_for_status()
```

For synchronous callers using `requests` or `httpx.Client`, reuse a
`requests.Session()` / `httpx.Client(timeout=TIMEOUT)` in the same way and pass
a `(connect, read)` timeout tuple on every `requests` call (ruff's `S113` flags
missing `requests` timeouts).

**When NOT to apply.** Single-shot CLI scripts that make one HTTP request and
exit — reusing a client across one call buys nothing, though setting an
explicit `timeout=` still applies so the script cannot hang forever.
