---
type: Best-Practice Rule
title: Turn foreign_keys on for every connection; it's off by default
description: Turn `foreign_keys` on for every connection; it's off by default.
tags: [schema, configuration]
x-bp-when: sqlite
---

**What.** Every connection runs `PRAGMA foreign_keys = ON` right after
connecting (in SQLITE-002's `CONNECTION_PRAGMAS`), before any transaction
starts, so an insert that references a missing row is rejected.

**Why.** SQLite parses `REFERENCES` clauses but doesn't enforce them
unless the connection enables enforcement. A connection that skips the
pragma writes orphan rows without any error. The setting isn't stored in
the file, and the pragma does nothing inside an open transaction, so the
place to set it is the connect path.

Source: <https://sqlite.org/foreignkeys.html>

> Foreign key constraints are disabled by default (for backwards compatibility), so must be enabled separately for each database connection.
> — SQLite 3.53.1 docs

**How.**

```python
import sqlite3

conn = sqlite3.connect("app.db", autocommit=True, timeout=5.0)
conn.execute("PRAGMA foreign_keys = ON")  # in CONNECTION_PRAGMAS (SQLITE-002), before any BEGIN
conn.execute("CREATE TABLE IF NOT EXISTS account (id INTEGER PRIMARY KEY) STRICT")
conn.execute(
    "CREATE TABLE IF NOT EXISTS transfer ("
    " id INTEGER PRIMARY KEY, source INTEGER NOT NULL REFERENCES account (id)) STRICT"
)
try:
    conn.execute("INSERT INTO transfer (source) VALUES (?)", (999,))
except sqlite3.IntegrityError:
    pass  # FOREIGN KEY constraint failed, as intended
```

**When NOT to apply.** A migration that rebuilds a table (the 12-step
`ALTER TABLE` procedure) needs enforcement off while it runs. It has to
turn it off outside the transaction, and then run
`PRAGMA foreign_key_check` ([SQLITE-018](../sqlite-ops/SQLITE-018--quick-check-integrity.md))
before turning it back on.
