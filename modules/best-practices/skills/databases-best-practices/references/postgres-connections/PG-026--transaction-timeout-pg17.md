---
type: Best-Practice Rule
title: Set `transaction_timeout` on PostgreSQL 17+ to cap chatty long-running transactions
description: Set `transaction_timeout` on PostgreSQL 17+ to cap chatty long-running transactions that evade statement and idle timeouts.
tags: [timeouts, resource-limits]
x-bp-when: postgres
x-bp-requires: postgres>=17
---

**What.** On PostgreSQL 17+, configure `transaction_timeout` alongside
`statement_timeout`, `lock_timeout`, and
`idle_in_transaction_session_timeout` (PG-014) on every application
connection (for example `transaction_timeout=60s`). Set it higher than
`statement_timeout` so individual slow queries still report as statement
timeouts, while a chatty loop of fast queries inside one open transaction
cannot run indefinitely.

**Why.** `statement_timeout` resets on every statement, and
`idle_in_transaction_session_timeout` only fires while the session sits
silent between statements. A bug that runs thousands of 5 ms queries in a
loop inside one transaction (an N+1 batch or retry loop) never triggers
either limit — yet it still holds row locks, pins the `xmin` horizon
against `AUTOVACUUM`, and ties up a pool slot indefinitely. PostgreSQL 17
introduced `transaction_timeout` to bound total wall-clock time from
`BEGIN` to `COMMIT`/`ROLLBACK` regardless of whether the session is active
or idle.

Source: <https://www.postgresql.org/docs/18/runtime-config-client.html#GUC-TRANSACTION-TIMEOUT>

> Terminate any session that spans longer than the specified amount of time in a transaction. The limit applies both to explicit transactions (started with BEGIN) and to an implicitly started transaction corresponding to a single statement.
> — PostgreSQL 18 docs (`transaction_timeout`)

**How.** Extend PG-014's startup parameters (pick the driver key per
PG-019):

```python
# psycopg v3:
connect_args = {
    "options": "-c statement_timeout=30s -c lock_timeout=5s"
    " -c idle_in_transaction_session_timeout=30s -c transaction_timeout=60s"
}

# asyncpg:
connect_args = {
    "server_settings": {
        "statement_timeout": "30s",
        "lock_timeout": "5s",
        "idle_in_transaction_session_timeout": "30s",
        "transaction_timeout": "60s",
    }
}
```

Override for a deliberately long transaction with
`SET LOCAL transaction_timeout = '5min'` (or set per role via
`ALTER ROLE app SET transaction_timeout = '60s'`).

**When NOT to apply.** Below PostgreSQL 17 (`transaction_timeout` does not
exist and passing it in startup options fails connection startup with
`unrecognized configuration parameter`). Never set it globally in
`postgresql.conf`, because long maintenance commands (`VACUUM`, `pg_dump`,
bulk backfills, migrations) will be terminated mid-run.
