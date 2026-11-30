---
type: Best-Practice Rule
title: STRICT tables, CHECK constraints, and money as integer cents
description: Use `STRICT` tables (`INTEGER PRIMARY KEY`, never `INT`), `CHECK` constraints, and money as integer cents.
tags: [schema, input-validation]
x-bp-when: sqlite
---

**What.** Every table is `STRICT`, and every column has a declared type.
Use `INTEGER PRIMARY KEY` (never `INT PRIMARY KEY`) for rowid primary keys.
Money is an `INTEGER` count of cents. `CHECK (balance >= 0)` and
`CHECK (amount > 0)` encode the invariants in the schema.

**Why.** An ordinary SQLite column stores a value of the wrong type if it
can't convert it (`'a lot'` in an `INTEGER` column is kept as text). A
`STRICT` table raises instead. It still converts losslessly, so `'123'`
becomes `123`. In a `STRICT` table, `INT` is a valid column type, but only
the exact spelling `INTEGER PRIMARY KEY` aliases the table's internal
`rowid` and auto-generates IDs on insert; `INT PRIMARY KEY` creates a
separate primary-key index and refuses `INSERT`s that omit `id` (or leaves
it `NULL`). A `REAL` is an IEEE double, which can't represent 0.10
exactly, so money kept as floats drifts; integer cents add up exactly.
`CHECK` constraints catch a buggy code path that tries to break an
invariant, even when that path bypasses the application's own
validation.

Source: <https://sqlite.org/stricttables.html>

> If the value cannot be losslessly converted in the specified datatype, then an SQLITE_CONSTRAINT_DATATYPE error is raised.
> — SQLite 3.53.1 docs

> CHECK constraints work the same.
> — SQLite 3.53.1 docs

**How.**

```python
import sqlite3

conn = sqlite3.connect("app.db", autocommit=True, timeout=5.0)
conn.execute(
    """CREATE TABLE IF NOT EXISTS account (
        id INTEGER PRIMARY KEY,  -- exact spelling INTEGER (not INT) aliases rowid
        name TEXT NOT NULL UNIQUE,
        balance INTEGER NOT NULL CHECK (balance >= 0)
    ) STRICT"""
)
conn.execute(
    """CREATE TABLE IF NOT EXISTS transfer (
        id INTEGER PRIMARY KEY,
        source INTEGER NOT NULL REFERENCES account (id),
        target INTEGER NOT NULL REFERENCES account (id),
        amount INTEGER NOT NULL CHECK (amount > 0)
    ) STRICT"""
)
```

**When NOT to apply.** A `STRICT` table can only be read or written by
SQLite 3.37.0 or later. Columns that are meant to hold values of mixed
types should use `ANY`, not a non-strict table. `CHECK` runs only on
writes, and `PRAGMA ignore_check_constraints` can turn it off, so it adds
a guard; it doesn't replace validation at the boundary.
