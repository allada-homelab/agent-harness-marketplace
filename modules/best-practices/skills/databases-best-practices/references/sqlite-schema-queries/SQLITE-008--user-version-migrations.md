---
type: Best-Practice Rule
title: "Migrations keyed on PRAGMA user_version: each step and its version bump in one BEGIN IMMEDIATE transaction, the version re-read under the lock"
description: Key migrations on `PRAGMA user_version`, each step and its bump in one `BEGIN IMMEDIATE` transaction.
tags: [migrations, concurrency, versioning]
x-bp-when: sqlite
---

**What.** Migrations are an ordered list, and each step is a list of SQL
statements. The migrate loop opens a write (`BEGIN IMMEDIATE`)
transaction on each pass and reads `PRAGMA user_version`. If the version
is below the number of steps, it runs step `version` and sets
`user_version = version + 1`, then commits. It stops when the version
equals the number of steps, and refuses to open a database whose version
is higher, meaning a schema newer than the code.

**Why.** SQLite DDL is transactional, and the `user_version` header field
is written in the same transaction (setting it and rolling back leaves it
unchanged, checked against SQLite 3.53.1). So a step either lands with
its version bump or not at all. Reading the version after
`BEGIN IMMEDIATE` has taken the write lock means two processes opening a
fresh file at once can't both apply the same step. `user_version` is
reserved for the application, so it needs no bookkeeping table.

Source: <https://sqlite.org/pragma.html#pragma_user_version>

> The user-version is an integer that is available to applications to use however they want. SQLite makes no use of the user-version itself.
> — SQLite 3.53.1 docs

From <https://sqlite.org/pragma.html#pragma_foreign_keys>, which is why migrations that change
foreign keys toggle enforcement outside the transaction:

> This pragma is a no-op within a transaction; foreign key constraint enforcement may only be enabled or disabled when there is no pending BEGIN or SAVEPOINT.
> — SQLite 3.53.1 docs

**How.** `write()` is the `BEGIN IMMEDIATE` context manager from
[SQLITE-005](../sqlite-connections/SQLITE-005--begin-immediate-writes.md):

```python
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

writer = sqlite3.connect("app.db", autocommit=True, timeout=5.0)


@contextmanager
def write() -> Iterator[sqlite3.Connection]:
    writer.execute("BEGIN IMMEDIATE")
    try:
        yield writer
        writer.execute("COMMIT")
    finally:
        if writer.in_transaction:
            writer.execute("ROLLBACK")


MIGRATIONS: list[Sequence[str]] = [
    ["CREATE TABLE account (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE) STRICT"],
    ["CREATE INDEX account_name ON account (name)"],
]


def migrate(migrations: Sequence[Sequence[str]]) -> None:
    while True:
        with write() as conn:
            version: int = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > len(migrations):
                raise RuntimeError(f"database is at schema {version}, newer than this code")
            if version == len(migrations):
                return
            for statement in migrations[version]:
                conn.execute(statement)
            # PRAGMA takes no bound parameters; the value is an int computed here, not input.
            conn.execute(f"PRAGMA user_version = {version + 1:d}")


migrate(MIGRATIONS)
```

**When NOT to apply.** A step that has to change `foreign_keys` (a table
rebuild) can't do it here, because that pragma does nothing inside a
transaction. Such a step needs its own path outside the write
transaction. Projects already using SQLAlchemy + Alembic should use
Alembic with `render_as_batch=True`
([SQLITE-022](../sqlite-connections/SQLITE-022--sqlite-blocking-asyncio-batch-alembic.md)). Something that already
owns the `user_version` field (another tool or library) needs a migrations
table instead. Steps have to be SQL only; data migrations that need
application code need a hook this design doesn't have.
