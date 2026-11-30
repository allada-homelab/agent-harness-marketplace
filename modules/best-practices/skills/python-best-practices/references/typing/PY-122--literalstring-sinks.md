---
type: Best-Practice Rule
title: Type your own SQL and shell sinks as `LiteralString`
description: Type your own SQL and shell-command sinks as `LiteralString` (PEP 675) with values passed separately, so pyright/basedpyright reject strings built from runtime input.
tags: [typing, sql, input-validation]
x-bp-requires: python>=3.11 or typing-extensions>=4.1
---

**What.** A repository's own helper that executes a SQL statement or a
shell command string takes that string as
[`LiteralString`](https://docs.python.org/3/library/typing.html#typing.LiteralString)
(PEP 675), not `str`, and takes the values as separate parameters.
Literals, and concatenations of literals, still type-check. A string
built from a runtime `str` does not.

**Why.** An f-string that interpolates user input into SQL is an
injection bug, and a `str` parameter accepts it silently. With
`LiteralString`, basedpyright 1.40.2 reports `Argument of type "str"
cannot be assigned to parameter "sql" of type "LiteralString"` at the
call site that built the string, before any review. The check is
pyright's. mypy 2.4.1 treats `LiteralString` as plain `str` and passed
the same f-string call without an error. So the protection holds only
in a project gated by pyright or basedpyright.

**How.**

```python
import sqlite3
from typing import LiteralString   # before 3.11: from typing_extensions

def query(conn: sqlite3.Connection, sql: LiteralString, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
    return conn.execute(sql, params).fetchall()

def find_user(conn: sqlite3.Connection, name: str) -> list[tuple[object, ...]]:
    return query(conn, "SELECT id FROM users WHERE name = ?", (name,))   # OK

# query(conn, f"SELECT id FROM users WHERE name = '{name}'")   -> type error
```

**When NOT to apply.** A statement that genuinely needs a dynamic
identifier, such as a table name chosen at runtime, can't be a literal.
Build it with the driver's own composition API (an identifier-quoting
helper) and give that helper the `LiteralString` boundary, rather than
widening the sink to `str`. A project checked only by mypy gets no
enforcement from the annotation. There, `LiteralString` is
documentation, and parameter binding is the real defence.
