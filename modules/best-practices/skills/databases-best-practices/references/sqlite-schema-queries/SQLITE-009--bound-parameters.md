---
type: Best-Practice Rule
title: Pass every value as a bound parameter
description: Pass every value as a bound parameter (pair with `LiteralString`, PY-122).
tags: [sql, input-validation]
x-bp-when: sqlite
---

**What.** Every value reaches SQL through a `?` placeholder and a
parameter tuple, never through string formatting. A name such as
`x'); DROP TABLE account; --` is stored as data. Pair with `LiteralString`
annotations on internal query helpers
([PY-122](../../../python-best-practices/references/typing/PY-122--literalstring-sinks.md)).

**Why.** Values formatted into SQL text can change the statement's
meaning (SQL injection), and quoting them by hand gets the escaping
wrong. Bound parameters are passed as values that can never be parsed as
SQL, and statements with identical text reuse the driver's
prepared-statement cache.

Source: <https://docs.python.org/3.14/library/sqlite3.html#sqlite3-placeholders>

> Always use placeholders instead of string formatting to bind Python values to SQL statements, to avoid SQL injection attacks
> — Python 3.14 docs

**How.**

```python
import sqlite3

conn = sqlite3.connect("app.db", autocommit=True, timeout=5.0)
conn.execute(
    "CREATE TABLE IF NOT EXISTS account ("
    "id INTEGER PRIMARY KEY, name TEXT NOT NULL, balance INTEGER NOT NULL) STRICT"
)
name, balance = "x'); DROP TABLE account; --", 100
account_id = conn.execute(
    "INSERT INTO account (name, balance) VALUES (?, ?) RETURNING id",
    (name, balance),
).fetchone()[0]
```

**When NOT to apply.** Only values can be bound. Identifiers and `PRAGMA`
arguments can't: `PRAGMA user_version = ?` is a syntax error. Format such
a value only when the code computed it, the way SQLITE-008 formats
`f"PRAGMA user_version = {version + 1:d}"` with `:d` so it can only
produce digits. Any other identifier that has to be spliced in must come
from a fixed allow-list in the code.
