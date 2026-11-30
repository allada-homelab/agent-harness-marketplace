---
type: Best-Practice Rule
title: Lock every row a transaction will change with SELECT … FOR UPDATE, in one consistent order (ORDER BY id)
description: Lock every row a transaction will change with `SELECT … FOR UPDATE` (or `FOR NO KEY UPDATE` for parent rows), in one consistent order (`ORDER BY id`).
tags: [concurrency, sql]
x-bp-when: postgres
---

**What.** A multi-row mutation (such as a transfer) runs in one
transaction. It locks every target row with
`SELECT … WHERE id IN (source, target) ORDER BY id FOR UPDATE` (or
`FOR NO KEY UPDATE` when primary/unique key columns are not modified),
checks invariants on the locked rows, updates them, and inserts the
audit/transfer record. Pair with `expire_on_commit=False` on the session
factory ([PG-018](../postgres-schema-sqlalchemy/PG-018--sqlalchemy-eager-loading-raise.md)) if attributes
on returned ORM objects are read after `async with session.begin():` exits.

**Why.** Two transfers in opposite directions (A→B and B→A) that each
lock their own source row first will deadlock. Each holds one row and
waits for the other, and Postgres aborts one of them. Locking in
ascending id order means both queue on the lower id, so one waits and
neither fails. Postgres sorts before it locks, so `ORDER BY id` is the
order the locks are taken in. Acquiring the row lock up front prevents
mid-transaction lock upgrades, and `FOR NO KEY UPDATE` avoids blocking
concurrent `INSERT`s into child tables that reference `account.id` via a
foreign key. The balance check reads rows nobody else can change before
`COMMIT`, so concurrent transfers can't overdraw. The `balance >= 0` check
constraint is a backstop, not the mechanism.

Sources: <https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-DEADLOCKS>,
<https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE>

> The best defense against deadlocks is generally to avoid them by
> being certain that all applications using a database acquire
> locks on multiple objects in a consistent order.
> — PostgreSQL 18.6 docs

> One should also ensure that the first lock acquired on
> an object in a transaction is the most restrictive mode that will be
> needed for that object.
> — PostgreSQL 18.6 docs

> This is because <literal>ORDER BY</literal> is applied first.
> The command sorts the result, but might then block trying to obtain a lock
> on one or more of the rows.
> — PostgreSQL 18.6 docs

**How.**

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Transfer


class InsufficientFundsError(Exception):
    pass


async def transfer(
    session: AsyncSession, source_id: int, target_id: int, amount: int
) -> Transfer:
    # Requires session from async_sessionmaker(expire_on_commit=False) (PG-018)
    # so callers can read `record.id` after the commit below.
    async with session.begin():
        # Every transfer locks in ascending id order, so A->B and B->A queue instead of deadlocking.
        # key_share=True emits FOR NO KEY UPDATE: enough here, since balances change but keys don't.
        # Use plain .with_for_update() (FOR UPDATE) when you delete the row or change its key.
        locked = await session.scalars(
            select(Account)
            .where(Account.id.in_((source_id, target_id)))
            .order_by(Account.id)
            .with_for_update(key_share=True)
        )
        accounts = {account.id: account for account in locked}
        if accounts[source_id].balance < amount:
            raise InsufficientFundsError(f"account {source_id} can't cover {amount}")
        accounts[source_id].balance -= amount
        accounts[target_id].balance += amount
        record = Transfer(source_id=source_id, target_id=target_id, amount=amount)
        session.add(record)
    return record
```

Reject `source_id == target_id` and missing accounts before indexing
`accounts`; both are omitted here. Use `.with_for_update()` (full
`FOR UPDATE`) when the transaction deletes the locked row or updates its
primary/unique key columns.

**When NOT to apply.** A single-row change doesn't need an explicit lock:
`UPDATE … SET balance = balance - :x WHERE id = :id AND balance >= :x` is
atomic. Under `READ COMMITTED`, if the sort column can change
concurrently, rows can come back out of order (ids never change here).
Hot rows serialize every transaction that touches them. For job queues use
`SKIP LOCKED` (PG-024), and for invariants that span many rows consider
`SERIALIZABLE` with retries.
