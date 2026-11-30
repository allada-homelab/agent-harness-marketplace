---
type: Best-Practice Rule
title: Use `SELECT … FOR UPDATE SKIP LOCKED` for database-backed job queues and worker claims
description: Use `SELECT … FOR UPDATE SKIP LOCKED` for database-backed job queues and worker claims.
tags: [concurrency, sql]
x-bp-when: postgres
---

**What.** When multiple workers claim pending jobs from a PostgreSQL table,
select the batch with `ORDER BY … LIMIT :n FOR UPDATE SKIP LOCKED` and
mark them claimed in the same short transaction (or inside a CTE
`UPDATE … FROM (SELECT … FOR UPDATE SKIP LOCKED)` returning the claimed
rows).

**Why.** Plain `SELECT … FOR UPDATE` blocks every other worker on the
first locked row, serializing the entire worker fleet behind one worker.
`SELECT` without locking lets two workers read the same pending row and
execute the same job twice. `SKIP LOCKED` atomically skips rows currently
locked by another worker's claim transaction, so every worker grabs a
disjoint batch with zero contention or double-claiming.

Source: <https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE>

> With SKIP LOCKED, any selected rows that cannot be immediately locked are skipped. Skipping locked rows provides an inconsistent view of the data, so this is not suitable for general purpose work, but can be used to avoid lock contention with multiple consumers accessing a queue-like table.
> — PostgreSQL 18.6 docs

**How.**

```python
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Job


async def claim_jobs(session: AsyncSession, worker_id: str, batch_size: int = 10) -> list[Job]:
    async with session.begin():
        subq = (
            select(Job.id)
            .where(Job.status == "pending", Job.run_at <= func.now())
            .order_by(Job.run_at, Job.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        rows = await session.scalars(
            update(Job)
            .where(Job.id.in_(subq))
            .values(status="running", claimed_by=worker_id, claimed_at=func.now())
            .returning(Job)
        )
        return list(rows)
```

Execute the claimed jobs *after* this transaction commits so no DB
transaction or row lock stays open while jobs run (PG-023). Add a partial
index `CREATE INDEX ix_job_pending ON job (run_at, id) WHERE status = 'pending'`
so the claim query stays fast as completed rows accumulate. Pair with
[FAPI-043](../../../fastapi-best-practices/references/path-operations/FAPI-043--background-tasks-limits.md)
when graduating work out of `BackgroundTasks`.

**When NOT to apply.** Never use `SKIP LOCKED` for queries that need a
consistent snapshot or exact totals (reporting, balances — use PG-013),
because skipped rows are silently omitted. At very high throughput
(tens of thousands of jobs per second) or fan-out pub/sub, move to a
dedicated broker (Redis Streams, RabbitMQ, NATS, Kafka) so queue churn
doesn't create `VACUUM` pressure on your primary database.
