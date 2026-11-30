---
type: Best-Practice Rule
title: "`PRAGMA optimize = 0x10002` at open (after migrations), periodically, and at close"
description: Run `PRAGMA optimize = 0x10002` at open (after migrations), periodically under `write_lock`, and at close.
tags: [performance]
x-bp-when: sqlite
x-bp-requires: sqlite>=3.46
---

**What.** Once migrations have run, the writer runs
`PRAGMA optimize = 0x10002` (holding `write_lock` when the writer is shared
across threads). A periodic `optimize()` call, which the application
schedules (hourly or daily) and which `close()` also calls, runs the same
mask.

**Why.** Query-planner statistics (`sqlite_stat1`) go stale as tables
grow, and a planner with stale or missing statistics can pick the wrong
index. `optimize` runs `ANALYZE` only on tables that look like they'd
benefit (bit `0x00002`). Bit `0x10000` makes it check every table, not
only the ones this connection's own queries have used. That matters
twice in this design: a freshly opened connection has used none, and
every query runs on the read-only reader connections, which can't
`ANALYZE`. So the writer, the only connection that can, has to look at
all tables every time. Running it after migrating also covers the
documented "after a schema change" case (a migration that creates
indexes). The `0x10000` bit was added in SQLite 3.46.0, so guard it with
a minimum-version check on `sqlite3.sqlite_version_info`.

Source: <https://sqlite.org/pragma.html#pragma_optimize>

> Applications that use long-lived database connections should run "PRAGMA optimize=0x10002;" when the connection is first opened, and then also run "PRAGMA optimize;" periodically, perhaps once per day or once per hour.
> — SQLite 3.53.1 docs

> All applications should run "PRAGMA optimize;" after a schema change, especially after one or more CREATE INDEX statements.
> — SQLite 3.53.1 docs

**How.**

```python
import sqlite3

# Check the SQLite library actually linked into this Python build (distro Linux
# Pythons typically link system libsqlite3; standalone/macOS/Windows builds bundle one).
MIN_SQLITE = (3, 46, 0)
if sqlite3.sqlite_version_info < MIN_SQLITE:
    raise RuntimeError(f"SQLite {sqlite3.sqlite_version} is older than {MIN_SQLITE}")

writer = sqlite3.connect("app.db", autocommit=True, check_same_thread=False, timeout=5.0)
# ... run migrations (SQLITE-008) ...
# Hold write_lock (SQLITE-005) if other threads can already reach `writer`.
with write_lock:
    writer.execute("PRAGMA optimize = 0x10002")  # at open; call again on a schedule and at close
```

**When NOT to apply.** Note that `0x10002` doesn't include `0x00010`, the
bit that caps `ANALYZE` with a temporary analysis limit. On very large
tables, add that bit (`0x10012`) or schedule the call off the hot path.
The pragma does nothing useful for a database without indexes.
