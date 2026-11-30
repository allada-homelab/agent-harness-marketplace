---
type: Best-Practice Rule
title: Never block an asyncio loop with `sqlite3`/`threading.Lock`; use `render_as_batch=True` with Alembic on SQLite
description: Never call `sqlite3` or hold its `threading.Lock` directly inside an `async def` event loop; offload via `asyncio.to_thread()` or `aiosqlite`, and set `render_as_batch=True` for Alembic on SQLite.
tags: [asyncio, migrations, concurrency]
x-bp-when: sqlite
---

**What.** Inside an `async def` application (FastAPI, aiohttp, asyncio
workers), never call synchronous `sqlite3` methods or acquire a
`threading.Lock` directly on the event loop: either offload each
unit-of-work function to a worker thread with `asyncio.to_thread()` or use
`aiosqlite` (e.g. `sqlite+aiosqlite:///...` with SQLAlchemy's async
engine). When managing a SQLite schema with Alembic, enable
`render_as_batch=True` in `env.py` so `ALTER` operations rewrite tables via
SQLite's copy-and-swap batch mode.

**Why.** `sqlite3` calls perform synchronous disk I/O and block for up to
`busy_timeout` (5 s) when another process holds the lock; acquiring
`threading.Lock` or `queue.SimpleQueue.get()` inside `async def` stalls the
entire event loop for every concurrent request (see
[PY-041](../../../python-best-practices/references/async/PY-041--blocking-io-in-async.md),
[FAPI-040](../../../fastapi-best-practices/references/path-operations/FAPI-040--async-vs-sync-handlers.md),
and [FAPI-070](../../../fastapi-best-practices/references/async-db/FAPI-070--sync-session-in-async-route.md)).
Separately, SQLite's native `ALTER TABLE` does not support dropping
constraints, altering column nullability/types, or adding foreign keys to
existing tables; Alembic's default `op.alter_column` / `op.drop_constraint`
fails with `NotImplementedError: No support for ALTER of constraints in
SQLite dialect` unless batch mode is enabled.

Sources: <https://alembic.sqlalchemy.org/en/latest/batch.html>,
<https://docs.python.org/3.14/library/asyncio-task.html#asyncio.to_thread>

> SQLite supports only a small subset of ALTER TABLE; Alembic's batch mode emits a create-new-table, copy-data, drop-old-table, rename sequence so migrations work identically on SQLite.
> — Alembic docs (summary)

**How.** Offloading a synchronous `sqlite3` store (SQLITE-005 / SQLITE-006)
from an async endpoint — run the entire transaction inside the worker
thread, never share a connection across awaits:

```python
import asyncio


def _record_event_sync(kind: str) -> int:
    with write() as conn:  # SQLITE-005 write_lock + BEGIN IMMEDIATE runs off the loop
        return conn.execute(
            "INSERT INTO event (kind) VALUES (?) RETURNING id", (kind,)
        ).fetchone()[0]


async def record_event(kind: str) -> int:
    return await asyncio.to_thread(_record_event_sync, kind)
```

Or with SQLAlchemy + `aiosqlite`, install the per-connection pragmas on the
sync engine's `connect` event (`SQLITE-002`):

```python
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine

engine = create_async_engine("sqlite+aiosqlite:///app.db")


@event.listens_for(engine.sync_engine, "connect")
def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:
    cursor = dbapi_conn.cursor()
    for pragma in CONNECTION_PRAGMAS:  # from SQLITE-002
        cursor.execute(pragma)
    cursor.close()
```

In Alembic `env.py`, enable batch mode only for SQLite so Postgres keeps
native DDL:

```python
is_sqlite = connection.dialect.name == "sqlite"
context.configure(
    connection=connection,
    target_metadata=Base.metadata,
    render_as_batch=is_sqlite,
)
```

**When NOT to apply.** Purely synchronous apps or FastAPI `def` routes
(which Starlette already dispatches to a threadpool) can call the
`sqlite3` store directly without `asyncio.to_thread()`. Projects using
hand-written `PRAGMA user_version` migrations
([SQLITE-008](../sqlite-schema-queries/SQLITE-008--user-version-migrations.md)) do not use Alembic
and don't need `render_as_batch`.
