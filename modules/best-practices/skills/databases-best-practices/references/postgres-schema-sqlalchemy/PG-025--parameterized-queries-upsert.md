---
type: Best-Practice Rule
title: Parameterize values, quote dynamic identifiers with `psycopg.sql.Identifier`, and use atomic `ON CONFLICT … RETURNING`
description: Parameterize every value, quote dynamic identifiers with `psycopg.sql.Identifier`, and use `INSERT … ON CONFLICT … DO UPDATE … RETURNING` for atomic upserts.
tags: [sql, input-validation, concurrency]
x-bp-when: postgres
---

**What.** Pass every runtime value as a bound parameter (SQLAlchemy
expression parameters or `psycopg` `%s` / `%(name)s` placeholders) — never
interpolate values with f-strings, `%`, or `+`, and type internal raw-SQL
helpers with `LiteralString`
([PY-122](../../../python-best-practices/references/typing/PY-122--literalstring-sinks.md)). When a
table or column identifier must be dynamic, validate it against an
allow-list and compose it with `psycopg.sql.SQL` + `psycopg.sql.Identifier`.
For idempotent insert-or-update, use atomic
`INSERT … ON CONFLICT … DO UPDATE SET … RETURNING` instead of
`SELECT`-then-`INSERT`/`UPDATE`.

**Why.** Interpolating values into SQL strings causes SQL injection and
defeats prepared-statement reuse. Hand-quoting dynamic identifiers breaks
on embedded double quotes or mixed-case names; `psycopg.sql.Identifier`
quotes safely using Postgres's exact identifier rules. A separate
`SELECT` followed by `INSERT` or `UPDATE` races under concurrency (two
requests both miss the `SELECT`, and the second crashes with
`UniqueViolation`); `ON CONFLICT … DO UPDATE … RETURNING` executes
atomically in one round trip (the PostgreSQL counterpart to
[SQLITE-017](../sqlite-schema-queries/SQLITE-017--upsert-over-insert-or-replace.md)).

Sources: <https://www.psycopg.org/psycopg3/docs/api/sql.html>,
<https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#insert-on-conflict-upsert>

> Never, never, NEVER use Python string concatenation (+) or string parameters interpolation (%) to pass variables to a SQL query string.
> — psycopg 3 docs

**How.** Atomic upsert with SQLAlchemy 2.0's PostgreSQL dialect:

```python
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User


async def upsert_user(session: AsyncSession, email: str, display_name: str) -> User:
    stmt = pg_insert(User).values(email=email, display_name=display_name)
    stmt = (
        stmt.on_conflict_do_update(
            index_elements=[User.email],
            set_={"display_name": stmt.excluded.display_name},
        )
        .returning(User)
    )
    user = await session.scalar(stmt)
    assert user is not None
    return user
```

Dynamic identifier composition with `psycopg.sql` (values still bound):

```python
from psycopg import sql

ALLOWED_SORT_COLUMNS = frozenset({"created_at", "amount", "id"})


def build_sorted_query(sort_col: str) -> sql.Composed:
    if sort_col not in ALLOWED_SORT_COLUMNS:
        raise ValueError(f"unsupported sort column: {sort_col!r}")
    return sql.SQL("SELECT id, amount FROM invoice WHERE customer_id = %s ORDER BY {col} DESC").format(
        col=sql.Identifier(sort_col)
    )
```

**When NOT to apply.** Never skip parameterization for runtime values —
there is no safe exception for untrusted input. `ON CONFLICT` requires a
matching `PRIMARY KEY` or `UNIQUE` index (partial unique indexes require
repeating the matching `index_where` predicate). Note that `ON CONFLICT DO
UPDATE` consumes a sequence value on conflicted inserts and creates a dead
tuple on no-op updates; add a `WHERE target.col IS DISTINCT FROM
EXCLUDED.col` guard when most upserts are unchanged.
