---
type: Best-Practice Rule
title: One writer connection and a pool of read-only (mode=ro) readers, each read in one explicit transaction
description: One writer connection and a pool of `mode=ro` readers (opened after WAL is enabled), each read in one explicit transaction.
tags: [concurrency, least-privilege]
x-bp-when: sqlite
---

**What.** Open one read-write connection, serialized by a
`threading.Lock`, verify `PRAGMA journal_mode = WAL` (SQLITE-001), and
apply `CONNECTION_PRAGMAS` (SQLITE-002). Open a fixed pool of connections
with the URI parameter `mode=ro`, handed out through a `queue.SimpleQueue`.
The read path wraps its block in `BEGIN … ROLLBACK`, so every statement in
the block reads from one snapshot, pinned at the block's first read.

**Why.** SQLite allows one writer at a time, so a single writer
connection behind a lock matches the engine and keeps in-process writers
from contending for the file lock. In WAL mode, readers on their own
connections never wait for the writer. With an explicit transaction, a
multi-statement read (a balance, then that account's transfers) can't see
half of a concurrent write. `mode=ro` makes a stray write fail with
"readonly" instead of running.

Source: <https://sqlite.org/isolation.html>

> WAL mode permits simultaneous readers and writers.
> — SQLite 3.53.1 docs

> When a read transaction starts, that reader continues to see an unchanging "snapshot" of the database file as it existed at the moment in time when the read transaction started. Any write transactions that commit while the read transaction is active are still invisible to the read transaction
> — SQLite 3.53.1 docs

**How.**

```python
import queue
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# Reuse CONNECTION_PRAGMAS from SQLITE-002.
CONNECTION_PRAGMAS = (
    "PRAGMA trusted_schema = OFF",
    "PRAGMA foreign_keys = ON",
    "PRAGMA synchronous = NORMAL",
    "PRAGMA cache_size = -65536",
    "PRAGMA temp_store = MEMORY",
    "PRAGMA journal_size_limit = 67108864",
)


def connect(path: Path, *, read_only: bool) -> sqlite3.Connection:
    uri = f"{path.resolve().as_uri()}?mode={'ro' if read_only else 'rwc'}"
    conn = sqlite3.connect(
        uri, uri=True, autocommit=True, check_same_thread=False, timeout=5.0
    )
    for pragma in CONNECTION_PRAGMAS:
        conn.execute(pragma)
    return conn


path = Path("app.db")
writer = connect(path, read_only=False)  # guarded by a threading.Lock (SQLITE-005)
mode = writer.execute("PRAGMA journal_mode = WAL").fetchone()[0]
if mode != "wal":
    writer.close()
    raise RuntimeError(f"journal_mode is {mode!r}, not 'wal'")

readers: queue.SimpleQueue[sqlite3.Connection] = queue.SimpleQueue()
for _ in range(4):
    readers.put(connect(path, read_only=True))


@contextmanager
def read() -> Iterator[sqlite3.Connection]:
    """A read transaction on a pooled read-only connection (blocks if all are in use)."""
    conn = readers.get()
    try:
        conn.execute("BEGIN")
        try:
            yield conn
        finally:
            if conn.in_transaction:  # a read has nothing to commit; never pool an open transaction
                conn.execute("ROLLBACK")
    finally:
        readers.put(conn)


with read() as conn:
    tables = conn.execute("SELECT count(*) FROM sqlite_schema").fetchone()[0]
```

**When NOT to apply.** Keep read blocks short. An open read transaction
stops a checkpoint from resetting the WAL, so a reader that holds one
indefinitely lets the `-wal` file grow
([SQLITE-021](../sqlite-ops/SQLITE-021--wal-size-limit-checkpoint.md)). A block that reads and then
decides to write must use the write path for the whole thing
(SQLITE-005), not a read followed by a write. In an `asyncio` app, never
call `write_lock` or `readers.get()` directly on the event loop — offload
to a worker thread or use `aiosqlite` (SQLITE-022). Several processes each
get their own writer connection and serialize on the file lock through
`busy_timeout`, not on the Python lock.
