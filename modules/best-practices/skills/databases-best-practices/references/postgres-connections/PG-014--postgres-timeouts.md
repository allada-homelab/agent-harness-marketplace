---
type: Best-Practice Rule
title: Give app connections a statement_timeout, lock_timeout and idle_in_transaction_session_timeout; give migrations a short lock_timeout
description: Set `statement_timeout`, a shorter `lock_timeout`, and `idle_in_transaction_session_timeout` on every app connection (`options` for `psycopg`, `server_settings` for `asyncpg`); set `SET LOCAL lock_timeout` before migration DDL.
tags: [timeouts, migrations, resource-limits]
x-bp-when: postgres
---

**What.** Every application connection starts with a `statement_timeout`,
a shorter `lock_timeout`, and an `idle_in_transaction_session_timeout`,
set from settings through the driver's startup parameters (`options` for
`psycopg` v3; `server_settings` for `asyncpg` — see PG-019). On
PostgreSQL 17+, also set `transaction_timeout` (PG-026). A migration sets
`SET LOCAL lock_timeout` before DDL. A transaction that is known to run
long raises its own limit with `SET LOCAL`, which ends with the
transaction.

**Why.** All three default to zero, meaning no limit. A runaway query
holds its pool connection (PG-001) and its locks until someone kills it. A
statement stuck waiting on a lock holds its connection the whole time,
too. DDL is the sharp case. Checked live on PostgreSQL 18.6: while one
transaction had read `item`, an `ALTER TABLE item ADD COLUMN` waited for
its lock. A plain `SELECT … WHERE id = 1` from a third session then queued
behind the `ALTER` and was cancelled by its 1 s `statement_timeout`. With
`SET LOCAL lock_timeout = '500ms'` the `ALTER` gave up instead
(`LockNotAvailable: canceling statement due to lock timeout`), and the
deploy can retry.

A session that opens a transaction and then goes quiet (a handler that
awaits an HTTP call after its first `UPDATE` — see PG-023) is not running
a statement, so `statement_timeout` never fires; it keeps its row locks
and its pool connection, and blocks vacuum of dead rows. Checked live on
PostgreSQL 18.7: a second session's `UPDATE` of the locked row failed
after its 6 s `lock_timeout` while the first sat `idle in transaction`;
with `-c idle_in_transaction_session_timeout=2s` the server terminated the
idle session and the second `UPDATE` went through after 2.0 s. The
terminated client's next query raised
`IdleInTransactionSessionTimeout: terminating connection due to
idle-in-transaction timeout`. Passing libpq's `options` key to `asyncpg`
raises `TypeError: connect() got an unexpected keyword argument 'options'`,
so the `connect_args` key must match the driver.

Source: <https://www.postgresql.org/docs/18/runtime-config-client.html#GUC-STATEMENT-TIMEOUT>

> Abort any statement that takes more than the specified amount of time. … A value of zero (the default) disables the timeout.
> — PostgreSQL 18.6 docs

> Abort any statement that waits longer than the specified amount of time while attempting to acquire a lock on a table, index, row, or other database object.
> — PostgreSQL 18.6 docs

> Note that if statement_timeout is nonzero, it is rather pointless to set lock_timeout to the same or larger value, since the statement timeout would always trigger first.
> — PostgreSQL 18.6 docs

> This option can be used to ensure that idle sessions do not hold locks for an unreasonable amount of time. Even when no significant locks are held, an open transaction prevents vacuuming away recently-dead tuples that may be visible only to this transaction; so remaining idle for a long time can contribute to table bloat.
> — PostgreSQL 18.7 docs (`idle_in_transaction_session_timeout`)

**How.** Extend PG-001's engine with driver-appropriate `connect_args`:

```python
# With psycopg v3 (postgresql+psycopg:// — recommended default, PG-019):
def make_psycopg_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url(),
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        pool_timeout=settings.pool_timeout,
        pool_pre_ping=True,
        pool_recycle=1800,
        # libpq startup options: applied to every new connection, before any query
        connect_args={
            "options": "-c statement_timeout=30s -c lock_timeout=5s"
            " -c idle_in_transaction_session_timeout=60s"
        },
    )


# With asyncpg (postgresql+asyncpg:// — uses server_settings, NOT options):
def make_asyncpg_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url(),
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        pool_timeout=settings.pool_timeout,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={
            "server_settings": {
                "statement_timeout": "30s",
                "lock_timeout": "5s",
                "idle_in_transaction_session_timeout": "60s",
            }
        },
    )
```

`pool_pre_ping` (PG-001) replaces a connection the server terminated; the
request that held it fails and must roll back and retry. On PostgreSQL
17+, add `transaction_timeout` to the same startup parameters (PG-026).

In a migration, before DDL on a busy table:

```python
op.execute("SET LOCAL lock_timeout = '3s'")
op.add_column("item", sa.Column("note", sa.Text()))
```

Checked live: `current_setting()` showed both values on a new connection;
`pg_sleep(3)` under a 1 s limit raised `QueryCanceled: canceling statement
due to statement timeout`; and a `SET LOCAL` override was back to the
connection value after `ROLLBACK`. `ALTER ROLE app SET statement_timeout =
'30s'` is the server-side alternative (new sessions picked it up).

**When NOT to apply.** Not in `postgresql.conf`: the docs say a global
value "is not recommended because it would affect all sessions". That
includes migrations, backups and admin work. Batch jobs and reports that
legitimately run long set their own higher limit rather than going without
one. A pooler between the app and Postgres may not pass startup `options`
or `server_settings` through; check the setting on a live connection
(`SHOW statement_timeout`), or use `ALTER ROLE … SET` instead. Set the
idle limit above the longest legitimate pause between statements in a
transaction; waiting on a user or remote API inside an open transaction
is the bug it catches (PG-023).
