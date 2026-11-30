---
type: Best-Practice Rule
title: Python sqlite3 with autocommit=True (3.12+) and check_same_thread=False, one thread per connection at a time
description: Use `sqlite3` with `autocommit=True` (3.12+; `isolation_level=None` on 3.11) and `check_same_thread=False`, one thread per connection at a time.
tags: [concurrency, compatibility]
x-bp-when: sqlite
x-bp-requires: python>=3.12
---

**What.** Open connections with
`sqlite3.connect(uri, uri=True, autocommit=True, check_same_thread=False)`.
Every transaction is an explicit `BEGIN IMMEDIATE`/`BEGIN` …
`COMMIT`/`ROLLBACK` (SQLITE-005, SQLITE-006). A lock (the writer) or a
queue (the readers) makes sure only one thread uses a connection at a
time. On Python 3.11 (where `autocommit=` does not exist), pass
`isolation_level=None` for the same autocommit behavior.

**Why.** The Python docs recommend `autocommit=False`, but in that mode
`sqlite3` keeps a transaction open at all times and opens it with
`BEGIN DEFERRED`. That would give the writer deferred transactions
(SQLITE-005's `SQLITE_BUSY_SNAPSHOT`), and give every idle pooled reader
a permanently open read transaction, which pins a stale snapshot and
holds up WAL checkpoints. `autocommit=True` gives control to SQLite's own
autocommit mode, so the code decides where each transaction starts. The
pre-3.12 default (`LEGACY_TRANSACTION_CONTROL`) opens transactions
implicitly before some statements, and the code shouldn't have to know
which. `check_same_thread=False` is needed because a pooled connection is
created on one thread and used on others. It's safe because the pool, not
the driver, guarantees one user at a time.

Source: <https://docs.python.org/3.14/library/sqlite3.html#sqlite3-transaction-control-autocommit>

> "sqlite3" ensures that a transaction is always open, so "connect()", "Connection.commit()", and "Connection.rollback()" will implicitly open a new transaction (immediately after closing the pending one, for the latter two). "sqlite3" uses "BEGIN DEFERRED" statements when opening transactions.
> — Python 3.14 docs

> If "False", the connection may be accessed in multiple threads; write operations may need to be serialized by the user to avoid data corruption.
> — Python 3.14 docs

**How.**

```python
import sqlite3
from pathlib import Path

uri = f"{Path('app.db').resolve().as_uri()}?mode=rwc"
conn = sqlite3.connect(
    uri, uri=True, autocommit=True, check_same_thread=False, timeout=5.0
)
assert not conn.in_transaction  # nothing opens a transaction until the code runs BEGIN
```

On Python 3.11, replace `autocommit=True` with `isolation_level=None` — it
disables Python's implicit `BEGIN` in the same way so explicit
`BEGIN IMMEDIATE` / `BEGIN` works cleanly.

**When NOT to apply.** A single-threaded script with one connection can
keep the default `check_same_thread=True`, and `autocommit=False` with
`commit()` is fine for simple code with only one writer. Don't share one
connection between threads that use it at the same time:
`check_same_thread=False` removes the check, not the need for
serialization.
