---
type: Best-Practice Rule
title: Start write transactions with BEGIN IMMEDIATE, and roll back a failed COMMIT only if a transaction is still open
description: Start writes with `BEGIN IMMEDIATE`; roll back a failed `COMMIT` only if `in_transaction`.
tags: [concurrency, error-handling]
x-bp-when: sqlite
---

**What.** The write path runs `BEGIN IMMEDIATE`, yields the connection,
then runs `COMMIT`. In a `finally`, it runs `ROLLBACK` only if
`conn.in_transaction` is still true. That covers the block raising, and
it covers `COMMIT` itself failing.

**Why.** A plain `BEGIN` is deferred: the transaction starts as a read,
and only takes the write lock at its first write. In WAL mode, if another
connection commits in between, that upgrade fails with
`SQLITE_BUSY_SNAPSHOT`, in the middle of the transaction. Waiting can't
fix it, because the snapshot is stale and the whole transaction has to
restart. `BEGIN IMMEDIATE` takes the write lock up front, so the only
place it waits is `BEGIN`, which is where `busy_timeout` handles it.
Nothing after that returns `SQLITE_BUSY`. A failed `COMMIT` (a deferred
foreign-key violation, or `SQLITE_BUSY`) can leave the transaction open,
and a connection returned in that state breaks the next `BEGIN`. After
errors such as `SQLITE_FULL` or `SQLITE_IOERR`, SQLite may already have
rolled back, and an unconditional `ROLLBACK` would then raise and hide
the original error
(<https://sqlite.org/lang_transaction.html#response_to_errors_within_a_transaction>).

Source: <https://sqlite.org/isolation.html>

> The attempt by X to escalate its transaction from a read transaction to a write transaction fails with an SQLITE_BUSY_SNAPSHOT error because the snapshot of the database being viewed by X is no longer the latest version of the database.
> — SQLite 3.53.1 docs

> If the BEGIN IMMEDIATE operation succeeds, then no subsequent operations in that transaction will ever fail with an SQLITE_BUSY error.
> — SQLite 3.53.1 docs

**How.**

```python
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager

writer = sqlite3.connect(
    "app.db", autocommit=True, check_same_thread=False, timeout=5.0
)
write_lock = threading.Lock()


@contextmanager
def write() -> Iterator[sqlite3.Connection]:
    """A write transaction: commits when the block ends, rolls back if the block or COMMIT raises."""
    with write_lock:
        writer.execute("BEGIN IMMEDIATE")
        try:
            yield writer
            writer.execute("COMMIT")
        finally:
            # A failed COMMIT leaves the transaction open; after some errors (SQLITE_FULL, IOERR)
            # SQLite has already rolled back, and a second ROLLBACK would mask the real error.
            if writer.in_transaction:
                writer.execute("ROLLBACK")


with write() as conn:
    conn.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT) STRICT")
```

**When NOT to apply.** Read-only work shouldn't use it, because it takes
the single write lock (SQLITE-006 covers reads). `BEGIN EXCLUSIVE` gains
nothing over `IMMEDIATE` in WAL mode.
