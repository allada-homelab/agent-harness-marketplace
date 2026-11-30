---
type: Best-Practice Rule
title: Configure `async_sessionmaker(expire_on_commit=False)` and explicit eager loading (`selectinload` + `lazy="raise"`)
description: Configure `async_sessionmaker(expire_on_commit=False)` and explicit eager loading (`selectinload`/`joinedload` + `lazy="raise"`) to prevent `MissingGreenlet` crashes.
tags: [asyncio, sql, performance]
x-bp-when: sqlalchemy
---

**What.** Build async sessions through
`async_sessionmaker(engine, expire_on_commit=False)` (never bare
`AsyncSession(engine)`), default ORM relationships to `lazy="raise"`
(or `lazy="raise_on_sql"`), and explicitly load every relationship a
response needs via `selectinload()` or `joinedload()` before Pydantic
serializes the ORM object. See
[PG-018](../../../databases-best-practices/references/postgres-schema-sqlalchemy/PG-018--sqlalchemy-eager-loading-raise.md)
and [PG-027](../../../databases-best-practices/references/postgres-schema-sqlalchemy/PG-027--sqlalchemy-2-declarative-style.md)
for the database-side SQLAlchemy 2.0 details.

**Why.** SQLAlchemy's default `expire_on_commit=True` expires every
loaded attribute on `await session.commit()`. In FastAPI, returning an
ORM model to Pydantic response serialization (or accessing `order.items`
in a route) then triggers an implicit synchronous lazy load — which
cannot `await` inside attribute access and crashes at runtime with
`sqlalchemy.exc.MissingGreenlet: greenlet_spawn has not been called`.
Setting `lazy="raise"` turns accidental lazy loads into immediate,
obvious test failures instead of production 500s or hidden N+1 queries.

**How.**

```python
from sqlalchemy import ForeignKey, select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, selectinload

session_factory = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    # Fail loudly instead of silently triggering async-incompatible lazy SQL:
    items: Mapped[list["OrderItem"]] = relationship(lazy="raise")


@router.get("/orders/{order_id}")
async def get_order(order_id: int, db: DbSession) -> OrderOut:
    stmt = (
        select(Order)
        .where(Order.id == order_id)
        .options(selectinload(Order.items))
    )
    order = await db.scalar(stmt)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return OrderOut.model_validate(order)
```

**When NOT to apply.** Purely synchronous SQLAlchemy apps where `def`
routes run in threads — implicit lazy loads won't raise `MissingGreenlet`
there, though `lazy="raise"` + `selectinload` still pays off to prevent
N+1 query regressions.
