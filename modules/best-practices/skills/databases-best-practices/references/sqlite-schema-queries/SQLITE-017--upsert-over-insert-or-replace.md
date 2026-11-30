---
type: Best-Practice Rule
title: Insert-or-update with UPSERT (`ON CONFLICT … DO UPDATE`), never `INSERT OR REPLACE`
description: Insert-or-update with UPSERT (`ON CONFLICT(col) DO UPDATE SET … = excluded.…`); `INSERT OR REPLACE` deletes the row (new id, FK cascades).
tags: [sql, concurrency]
x-bp-when: sqlite
---

**What.** To insert a row or update the one that already holds its unique
key, use `INSERT … ON CONFLICT(<unique cols>) DO UPDATE SET col =
excluded.col` (or `DO NOTHING`). Don't use `INSERT OR REPLACE` /
`REPLACE`, and don't use a `SELECT` followed by a branch.

**Why.** `REPLACE` doesn't update the row. It deletes it and inserts a new
one. Checked live with `foreign_keys = ON`
([SQLITE-004](../sqlite-connections/SQLITE-004--foreign-keys-pragma.md)): `INSERT OR REPLACE` on
an existing `email` gave the user a new `id` (1 → 2) and cascade-deleted
that user's posts. The UPSERT kept `id` 1 and the posts.
Select-then-insert is two statements and an application branch for
something SQLite does in one. The conflict target must match a real
`PRIMARY KEY` or `UNIQUE` constraint. If it doesn't, the statement fails
(`ON CONFLICT clause does not match any PRIMARY KEY or UNIQUE constraint`)
rather than silently inserting. (PostgreSQL uses the same idiom; see
[PG-025](../postgres-schema-sqlalchemy/PG-025--parameterized-queries-upsert.md).)

Sources: <https://sqlite.org/lang_upsert.html>, <https://sqlite.org/lang_conflict.html>

> UPSERT is a clause added to INSERT that causes the INSERT to behave as an UPDATE or a no-op if the INSERT would violate a uniqueness constraint.
> — SQLite 3.53.1 docs

> To use the value that would have been inserted had the constraint not failed, add the special "excluded." table qualifier to the column name.
> — SQLite 3.53.1 docs

> When a UNIQUE or PRIMARY KEY constraint violation occurs, the REPLACE algorithm deletes pre-existing rows that are causing the constraint violation prior to inserting or updating the current row
> — SQLite 3.53.1 docs

**How.**

```python
conn.execute(
    """INSERT INTO user (email, name) VALUES (?, ?)
       ON CONFLICT(email) DO UPDATE SET name = excluded.name""",
    (email, name),
)
```

UPSERT works with `executemany` ([SQLITE-013](../sqlite-ops/SQLITE-013--batch-writes-transaction.md))
and with `RETURNING` (SQLITE-016), which "reports both inserted and updated
rows". For `INSERT … SELECT … ON CONFLICT`, give the `SELECT` a `WHERE`
clause (even `WHERE true`). Without one, the parser can read `ON` as a
join constraint.

**When NOT to apply.** Rows with no natural unique key: there is nothing
to conflict on, so add the constraint first. `INSERT OR IGNORE` is fine
when skipping a duplicate is all you need, but `ON CONFLICT(col) DO
NOTHING` names the constraint it means to skip. UPSERT needs SQLite 3.24.0
(2018); every supported distro ships a newer one.
