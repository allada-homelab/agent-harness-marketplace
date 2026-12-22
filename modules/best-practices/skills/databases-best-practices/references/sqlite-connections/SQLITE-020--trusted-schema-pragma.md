---
type: Best-Practice Rule
title: Turn `PRAGMA trusted_schema` OFF on every connection that opens a file from another trust domain or registers SQL functions
description: Run `PRAGMA trusted_schema = OFF` (and Python 3.12+ `SQLITE_DBCONFIG_DEFENSIVE`) on connections opening untrusted files or registering custom SQL functions.
tags: [least-privilege, input-validation]
x-bp-when: sqlite
x-bp-requires: python>=3.12
generated: {by: "process:defect-fix", at: "2026-12-21T04:33:37.613666Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:33:37.613666Z", x-bp-against: "CPython v3.15.3 docs: Connection.setconfig and connect(autocommit=) versionadded 3.12"}
sources:
  - {id: "cpython-sqlite3", resource: "https://github.com/python/cpython/blob/3c3c05ec04b6/Doc/library/sqlite3.rst"}
  - {id: "sqlite-trusted-schema", resource: "https://sqlite.org/pragma.html#pragma_trusted_schema"}
---

**What.** Run `PRAGMA trusted_schema = OFF` right after `connect()`, before
any other statement (included first in SQLITE-002's `CONNECTION_PRAGMAS`).
On Python 3.12+, also enable `conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)`
when opening untrusted files.

**Why.** The schema of a database file is SQL: views, triggers, `CHECK`
constraints, `DEFAULT`s and generated columns can all call SQL functions.
With the default ON, an uploaded, restored or shared file can name any
function your process registered (`create_function`) or any loaded
extension, and SQLite runs it with attacker-chosen arguments the first
time the view is read or the trigger fires. Checked live on Python 3.14.10 /
SQLite 3.53.1: a file with `CREATE VIEW vw AS SELECT app_shell(v) FROM t`
and an `AFTER INSERT` trigger calling `app_shell(new.v)` made the app's
Python function run on `SELECT * FROM vw` and on an `INSERT`. After
`PRAGMA trusted_schema=OFF` both statements raised
`OperationalError: unsafe use of app_shell()` and the function never ran.
Built-in functions, `CHECK` and generated columns kept working.
`SQLITE_DBCONFIG_DEFENSIVE` additionally blocks SQL statements that could
deliberately corrupt the database file (such as `PRAGMA writable_schema=ON`
or direct writes to shadow tables).

Source: <https://sqlite.org/pragma.html#pragma_trusted_schema>

> In order to maintain backwards compatibility, this setting is ON by default. There are advantages to turning it off, and most applications will be unaffected if it is turned off. For that reason, all applications are encouraged to switch this setting off on every database connection as soon as that connection is opened.
> — SQLite 3.53.1 docs

> any database file which might have ever been writable by an agent in a different security domain should be treated as suspect.
> — SQLite 3.53.1 docs (security)

**How.**

```python
import sqlite3


def open_untrusted(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, autocommit=True, timeout=5.0)
    conn.execute("PRAGMA trusted_schema = OFF")  # before create_function or any query
    conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)  # Python 3.12+
    conn.create_function("normalize", 1, lambda s: s.casefold(), deterministic=True)
    return conn
```

Add `PRAGMA quick_check` ([SQLITE-018](../sqlite-ops/SQLITE-018--quick-check-integrity.md)) for
files you did not write.

**When NOT to apply.** The app opens only databases it created itself and
registers no functions or extensions: the risk is nil, though the docs
still recommend OFF (so keeping it in SQLITE-002's `CONNECTION_PRAGMAS` is
free defense in depth). Under OFF, a view, trigger or `CHECK` in your own
schema that calls one of your own Python functions fails with
`unsafe use of <name>()` (Python cannot flag a function as innocuous), so
keep such logic in built-in SQL or in Python code. The pragma needs
SQLite 3.31.0 (2020); every supported distro ships a newer one.
