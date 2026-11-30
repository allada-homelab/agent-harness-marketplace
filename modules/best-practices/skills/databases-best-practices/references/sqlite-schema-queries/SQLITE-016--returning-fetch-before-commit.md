---
type: Best-Practice Rule
title: Read back generated values with RETURNING, and fetch every row before COMMIT
description: Read back generated values with `RETURNING`; `fetchall()` before `COMMIT`, never with `executemany`, rows in arbitrary order.
tags: [sql, error-handling]
x-bp-when: sqlite
---

**What.** When a write must report what SQLite filled in (the
`INTEGER PRIMARY KEY`, a `DEFAULT` timestamp, the row after an `UPDATE`),
add `RETURNING` to the statement instead of running a second `SELECT`.
Call `fetchall()` (or `fetchone()` for a single row) before the
transaction's `COMMIT`. Never pass a `RETURNING` statement to
`executemany`.

**Why.** One statement gives the values as written, with no second round
trip and no `lastrowid` bookkeeping. Two traps, both checked live on
Python 3.14.9 / SQLite 3.53.1. A cursor with unread `RETURNING` rows keeps
its statement open, so `COMMIT` fails with `OperationalError: cannot commit
transaction - SQL statements in progress`. And `executemany` with
`RETURNING` raised `InterfaceError: bad parameter or other API misuse`
after it had inserted the first row. (The Python docs say those rows are
"discarded".) Row order isn't guaranteed either, so match rows by a
returned key, not by position.

Source: <https://sqlite.org/lang_returning.html>

> The RETURNING clause is designed to provide the application with the values of columns that are filled in automatically by SQLite.
> — SQLite 3.53.1 docs

> The rows emitted by the RETURNING clause appear in an arbitrary order.
> — SQLite 3.53.1 docs

> The RETURNING clause does not report any additional database changes caused by foreign key constraints or triggers.
> — SQLite 3.53.1 docs

**How.** Uses the unified `finally:` rollback pattern from
[SQLITE-005](../sqlite-connections/SQLITE-005--begin-immediate-writes.md):

```python
import sqlite3

conn = sqlite3.connect("app.db", autocommit=True, timeout=5.0)
conn.execute("BEGIN IMMEDIATE")
try:
    rows = conn.execute(
        "INSERT INTO event (kind) VALUES (?), (?) RETURNING id, kind, created_at",
        ("signup", "login"),
    ).fetchall()  # read every row before COMMIT
    conn.execute("COMMIT")
finally:
    if conn.in_transaction:
        conn.execute("ROLLBACK")
ids = {kind: row_id for row_id, kind, _ in rows}  # by key, not position
```

**When NOT to apply.** Bulk inserts that don't need the generated values:
use `executemany` without `RETURNING`
([SQLITE-013](../sqlite-ops/SQLITE-013--batch-writes-transaction.md)). Values a trigger changes after
the write aren't in the output, so read those with a `SELECT`. `RETURNING`
needs SQLite 3.35.0 (2021); every supported Ubuntu LTS and Debian stable
ships a newer one.
