---
type: Best-Practice Rule
title: "Give every connection a busy timeout (in Python: `connect(timeout=)`)"
description: Give every connection a busy timeout (in Python, `connect(timeout=)` is it).
tags: [timeouts, concurrency]
x-bp-when: sqlite
---

**What.** Every connection is opened with
`sqlite3.connect(..., timeout=5.0)`. Python installs that as SQLite's
busy handler, so a connection that finds the database locked retries for
up to 5 s before raising `OperationalError` (`SQLITE_BUSY`).

**Why.** Without a busy handler, SQLite returns `SQLITE_BUSY` the moment
another connection holds the lock it needs. With in-process writers
already queued on a Python lock (SQLITE-006), that's another process
holding the write lock. In Python the `timeout` argument *is* the busy
timeout (`PRAGMA busy_timeout` reads 5000 afterwards), so a separate
PRAGMA would only restate it. 5.0 is also the default, but pass it
explicitly because the value is a decision. Other drivers and the C API
install no handler by default.

Sources: <https://sqlite.org/c3ref/busy_timeout.html>,
<https://docs.python.org/3.14/library/sqlite3.html#sqlite3.connect>

> This routine sets a busy handler that sleeps for a specified amount of time when a table is locked. The handler will sleep multiple times until at least "ms" milliseconds of sleeping have accumulated. After at least "ms" milliseconds of sleeping, the handler returns 0 which causes sqlite3_step() to return SQLITE_BUSY.
> — SQLite 3.53.1 docs

> How many seconds the connection should wait before raising an "OperationalError" when a table is locked.
> — Python 3.14 docs

**How.**

```python
import sqlite3

# timeout= is the busy timeout: wait up to 5 s for a lock instead of failing at once.
conn = sqlite3.connect("app.db", autocommit=True, timeout=5.0)
assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
```

**When NOT to apply.** It only helps with waits that can end. A deferred
transaction whose snapshot has gone stale fails at once with
`SQLITE_BUSY_SNAPSHOT`, whatever the timeout (see SQLITE-005).
Latency-critical paths may want a shorter timeout and to handle the error
themselves.
