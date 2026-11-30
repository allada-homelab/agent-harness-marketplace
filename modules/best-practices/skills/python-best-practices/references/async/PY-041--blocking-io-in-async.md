---
type: Best-Practice Rule
title: Never call blocking I/O inside async; use debug mode
description: Never call blocking I/O inside async (`requests`, `time.sleep`, sync DB drivers — see `FAPI-040`/`FAPI-070`); in dev, enable debug mode (`PYTHONASYNCIODEBUG=1` / `python -X dev`) with the `asyncio` logger at `DEBUG` to catch slow callbacks.
tags: [asyncio, performance]
x-bp-when: asyncio
---

**What.** Blocking calls that *don't* yield control are forbidden
inside async functions. The biggest offenders:

| Blocking | Async replacement |
|---|---|
| `requests.get(...)` | `httpx.AsyncClient.get(...)` |
| `time.sleep(n)` | `asyncio.sleep(n)` |
| `open(...).read()` | `aiofiles.open(...)` (or `asyncio.to_thread`) |
| `subprocess.run(...)` | `asyncio.create_subprocess_exec(...)` |
| `psycopg2` (sync) | `asyncpg` or `psycopg[async]` |
| `redis.Redis` | `redis.asyncio.Redis` |
| `boto3` | `aioboto3` (or `asyncio.to_thread` for occasional calls) |

Enable asyncio debug mode during development to detect violations.
The [asyncio-dev docs](https://docs.python.org/3/library/asyncio-dev.html#asyncio-debug-mode)
list four ways:

- set the `PYTHONASYNCIODEBUG=1` environment variable;
- run under the Python Development Mode (`python -X dev`);
- pass `debug=True` to `asyncio.run()`;
- call `loop.set_debug(True)`.

```bash
PYTHONASYNCIODEBUG=1 python -m myapp
python -X dev -m myapp          # also turns on debug mode, and shows ResourceWarning
```

Also show `ResourceWarning` (`python -W default`, which `-X dev`
implies) and set the `asyncio` logger to `logging.DEBUG`, so the
reports debug mode emits are visible.

**Why.** Blocking I/O in async has the same failure mode as CPU-bound
work (PY-040): the event loop stalls. The difference is that I/O
blocking is *common* — `requests` was the standard sync HTTP library
for a decade and everyone has it in muscle memory. Mixing `requests`
into an async handler is a routine mistake.

When debug mode is on, asyncio:

- logs callbacks that take longer than 100 ms (set the threshold
  with `loop.slow_callback_duration`) — this is what catches a
  blocking call;
- logs an I/O selector call that takes too long;
- raises from many non-threadsafe APIs (`loop.call_soon`,
  `loop.call_at`) when they are called from the wrong thread
  (see PY-101);
- adds the creation traceback to "coroutine ... was never awaited"
  warnings (PY-099) and to "Task exception was never retrieved" logs.

In production: leave debug mode off (it's heavier). In dev / CI:
turn it on.

**How.**

```python
# main.py
import asyncio
import logging
import os

async def main() -> None:
    ...

if __name__ == "__main__":
    debug = os.getenv("ENVIRONMENT") == "development"
    logging.basicConfig(level=logging.INFO)
    if debug:
        # Slow-callback warnings are emitted on the `asyncio` logger at WARNING/DEBUG;
        # raising only `asyncio` to DEBUG exposes them without drowning app logs.
        logging.getLogger("asyncio").setLevel(logging.DEBUG)
    asyncio.run(main(), debug=debug)
```

For tests with pytest-asyncio, the `env` option below comes from the
`pytest-env` plugin. Without that plugin, pytest ignores it and warns
`PytestConfigWarning: Unknown config option: env`. Running
`python -X dev -m pytest` works with no plugin.

```toml
[tool.pytest.ini_options]
env = [                  # needs pytest-env
  "PYTHONASYNCIODEBUG=1",
]
asyncio_mode = "auto"
```

For long-running blocking operations that you don't have an async
version of, `asyncio.to_thread()` offloads them; for HTTP, reuse a
configured `httpx.AsyncClient` with explicit timeouts (PY-129):

```python
# bad
async def handler() -> object:
    return requests.get(URL).json()  # blocks event loop

# good — quick wrap for sync-only libs
async def handler() -> object:
    return await asyncio.to_thread(lambda: requests.get(URL, timeout=10.0).json())

# best — reuse a shared async client with explicit timeouts (PY-129)
async def handler(client: httpx.AsyncClient) -> object:
    resp = await client.get(URL)
    resp.raise_for_status()
    return resp.json()
```

In FastAPI services, see also
[FAPI-040](../../../fastapi-best-practices/references/path-operations/FAPI-040--async-vs-sync-handlers.md)
(`async def` vs `def` route handlers) and
[FAPI-070](../../../fastapi-best-practices/references/async-db/FAPI-070--sync-session-in-async-route.md)
(never use a sync SQLAlchemy `Session` inside an `async def` route).

**When NOT to apply.** Two cases:

1. **Setup code at startup** that runs once before the event loop is hot — synchronous `boto3` calls to load config are fine; they don't block anything important because nothing is running yet.
2. **Sync-only libraries with no async equivalent.** Wrap in `asyncio.to_thread()`. The blocking is real but contained, and the cost is fine when the call frequency is low.
