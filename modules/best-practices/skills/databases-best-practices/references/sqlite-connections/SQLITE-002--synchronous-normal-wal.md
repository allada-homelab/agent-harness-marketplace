---
type: Best-Practice Rule
title: "synchronous=NORMAL with WAL: never corrupt, but the last commits can be lost on power loss"
description: "Use `synchronous=NORMAL` with WAL: never corrupt, but the last commits can be lost on power loss; define one canonical `CONNECTION_PRAGMAS` tuple."
tags: [performance, filesystem]
x-bp-when: sqlite
---

**What.** Every connection runs `PRAGMA synchronous = NORMAL` as part of
one shared `CONNECTION_PRAGMAS` tuple executed immediately after
`connect()`. The setting is per connection and isn't stored in the file.

**Why.** In WAL mode, NORMAL skips the fsync of the WAL at every commit
and syncs only around checkpoints. That is the difference between 619 and
18,173 commits per second in a commit-per-row benchmark (SQLite 3.53.1,
local disk; see [SQLITE-013](../sqlite-ops/SQLITE-013--batch-writes-transaction.md)). The trade-off is
exact: the database stays consistent, and an application crash loses
nothing, but a power loss or OS crash can roll back transactions that had
already committed.

Source: <https://sqlite.org/pragma.html#pragma_synchronous>

> WAL mode is always consistent with synchronous=NORMAL, but WAL mode does lose durability. A transaction committed in WAL mode with synchronous=NORMAL might roll back following a power loss or system crash. Transactions are durable across application crashes regardless of the synchronous setting or journal mode.
> — SQLite 3.53.1 docs

**How.** Keep every per-connection pragma in one canonical tuple and run it
on each new connection (composing SQLITE-002, SQLITE-004, SQLITE-012,
SQLITE-020, and [SQLITE-021](../sqlite-ops/SQLITE-021--wal-size-limit-checkpoint.md)):

```python
import sqlite3

# None of these persist in the database file, so every connection sets them.
CONNECTION_PRAGMAS = (
    "PRAGMA trusted_schema = OFF",  # SQLITE-020: block schema-triggered UDF calls
    "PRAGMA foreign_keys = ON",  # SQLITE-004: off by default, for backward compatibility
    "PRAGMA synchronous = NORMAL",  # SQLITE-002: safe with WAL; power loss can drop last commits, never corrupt
    "PRAGMA cache_size = -65536",  # SQLITE-012: 64 MiB page cache (negative means KiB)
    "PRAGMA temp_store = MEMORY",  # SQLITE-012: temp tables and indices (sorts, GROUP BY) stay off disk
    "PRAGMA journal_size_limit = 67108864",  # SQLITE-021: cap retained WAL file at 64 MiB after checkpoints
)


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, autocommit=True, timeout=5.0)
    for pragma in CONNECTION_PRAGMAS:
        conn.execute(pragma)
    return conn


conn = connect("app.db")
```

**When NOT to apply.** When a committed transaction must survive a power
loss (a payment someone has been told succeeded, an acknowledged
message), use `synchronous = FULL`. With a rollback journal, NORMAL
carries a small risk of corruption; this pairing only applies to WAL.
