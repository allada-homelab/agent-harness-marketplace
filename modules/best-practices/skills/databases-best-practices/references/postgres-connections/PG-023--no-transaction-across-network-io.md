---
type: Best-Practice Rule
title: Never hold a database transaction open across network I/O
description: Never hold a database transaction open across network I/O (HTTP calls, queues, sleeps).
tags: [concurrency, network, timeouts]
x-bp-when: postgres
generated: {by: "agent:claude-code", at: "2026-12-21T13:29:58.032844Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T13:29:12.903490Z", x-bp-against: "PostgreSQL 18 docs (2026-12-21)"}
  - {by: "agent:claude-code", at: "2026-12-21T13:29:58.032844Z", x-bp-against: "SQLAlchemy 2.0 and PostgreSQL 18 docs (2026-12-21)"}
---

**What.** Never perform HTTP requests, RPCs, webhook deliveries, LLM
calls, or message-broker publishes while a database transaction is open.
Read the inputs and close the transaction first, run the remote call, then
open a second short transaction to record the outcome (or write an outbox
row inside the transaction and let a separate worker deliver it).

**Why.** While a transaction is open waiting on a 10-second upstream HTTP
call, it holds: (1) a pooled DB connection (starving other requests under
PG-001's bounded pool), (2) any row locks it acquired (blocking concurrent
writers until `lock_timeout`), and (3) a Postgres transaction snapshot
(`xmin` horizon) that blocks `AUTOVACUUM` from reclaiming dead tuples
across the database. Under slow or failing upstream dependencies, every
API worker stalls on `pool_timeout` and `idle_in_transaction_session_timeout`
(PG-014) kills the sessions mid-flight.

Source: <https://www.postgresql.org/docs/18/routine-vacuuming.html#AUTOVACUUM>

> This approach is necessary to gain the benefits of multiversion concurrency control (MVCC, see Chapter 13): the row version must not be deleted while it is still potentially visible to other transactions. But eventually, an outdated or deleted row version is no longer of interest to any transaction.
> — PostgreSQL 18 docs

Source: <https://www.postgresql.org/docs/18/routine-vacuuming.html#VACUUM-FOR-WRAPAROUND>

> End long-running open transactions. You can find these by checking pg_stat_activity for rows where age(backend_xid) or age(backend_xmin) is large. Such transactions should be committed or rolled back, or the session can be terminated using pg_terminate_backend.
> — PostgreSQL 18 docs

**How.**

```python
import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


async def charge_order(
    session_factory: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    order_id: int,
) -> None:
    # 1. Short read/claim transaction: mark order pending and release connection.
    async with session_factory() as session, session.begin():
        order = await session.get(Order, order_id, with_for_update=True)
        if order is None or order.status != "new":
            return
        order.status = "charging"
        amount_cents = order.amount_cents

    # 2. Network I/O happens with NO open DB transaction or checked-out connection.
    resp = await http.post("https://payments.example/charge", json={"amount": amount_cents})
    resp.raise_for_status()
    charge_id = resp.json()["id"]

    # 3. Short write transaction to record the result.
    async with session_factory() as session, session.begin():
        order = await session.get(Order, order_id)
        assert order is not None
        order.status = "paid"
        order.charge_id = charge_id
```

When the side effect must be guaranteed to fire after commit (sending an
event or email), insert a row into an `outbox` table inside the business
transaction and have a background worker claim and dispatch it with
`SKIP LOCKED` (PG-024).

**When NOT to apply.** Truly local, sub-millisecond in-memory work inside
a transaction is fine; the rule targets external network calls, user waits,
and slow disk/CPU work. If a two-phase distributed workflow requires strict
cross-service atomicity, use a saga or transactional outbox rather than
holding a Postgres transaction open.
