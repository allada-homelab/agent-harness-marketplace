---
type: Best-Practice Rule
title: Set journal_mode=WAL on the writer and check the mode it returns
description: Set `journal_mode=WAL` on the writer and check the mode it returns.
tags: [concurrency, performance]
x-bp-when: sqlite
---

**What.** The writer runs `PRAGMA journal_mode = WAL` once at open, reads
the row it returns, and refuses to start unless it is `'wal'`. Readers
don't set it; WAL is a property of the database file.

**Why.** WAL lets readers and the writer run at the same time, which the
rest of this design depends on. The pragma doesn't raise when it can't
switch modes: it returns the mode that is actually in effect. Code that
ignores the result keeps running in rollback-journal mode, where the
writer and readers block each other, and nothing reports it.

Source: <https://sqlite.org/pragma.html#pragma_journal_mode>

> The new journal mode is returned. If the journal mode could not be changed, the original journal mode is returned.
> — SQLite 3.53.1 docs

> The WAL journaling mode is persistent; after being set it stays in effect across multiple database connections and after closing and reopening the database.
> — SQLite 3.53.1 docs

**How.**

```python
import sqlite3

writer = sqlite3.connect("app.db", autocommit=True, timeout=5.0)
mode = writer.execute("PRAGMA journal_mode = WAL").fetchone()[0]
if mode != "wal":
    writer.close()
    raise RuntimeError(f"journal_mode is {mode!r}, not 'wal'")
```

Pair WAL with a WAL size cap and shutdown checkpoint
([SQLITE-021](../sqlite-ops/SQLITE-021--wal-size-limit-checkpoint.md)).

**When NOT to apply.** Databases that must work over a network
filesystem, or be opened by processes on more than one host, can't use
WAL (see [SQLITE-014](../sqlite-ops/SQLITE-014--sqlite-fit-mmap.md)). An in-memory database
never reports `wal`, so this check rejects it; tests use a temporary file
instead.
