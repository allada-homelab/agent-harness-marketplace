---
type: Best-Practice Rule
title: Configure `async_sessionmaker(expire_on_commit=False)` and explicit eager loading (`selectinload`/`joinedload` + `lazy="raise"`)
description: Configure `async_sessionmaker(expire_on_commit=False)` and explicit eager loading (`selectinload`/`joinedload` + `lazy="raise"`) to eliminate async `MissingGreenlet` crashes and N+1 storms.
tags: [asyncio, sql, performance]
x-bp-when: sqlalchemy
generated: {by: "agent:claude-code", at: "2026-12-21T13:29:58.032844Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:33:16.589433Z", x-bp-against: "folded the sync-app caveat from retired FAPI-096; no upstream claim changed"}
  - {by: "process:defect-fix", at: "2026-12-21T13:29:12.479195Z", x-bp-against: "SQLAlchemy 2.0 docs (2026-12-21)"}
  - {by: "agent:claude-code", at: "2026-12-21T13:29:58.032844Z", x-bp-against: "SQLAlchemy 2.0 and PostgreSQL 18 docs (2026-12-21)"}
---

**What.** Construct async sessions through one shared
`async_sessionmaker(engine, expire_on_commit=False)` factory (never
`AsyncSession(engine)` per request with default `expire_on_commit=True`).
Mark ORM relationships `lazy="raise"` (or `lazy="raise_on_sql"`) by
default, and load needed relationships explicitly per query with
`selectinload()` (collections / 1-to-many) or `joinedload()` (scalar /
many-to-1).

**Why.** In SQLAlchemy's asyncio extension, implicit synchronous lazy I/O
is forbidden. With default `expire_on_commit=True`, committing a session
marks every ORM attribute expired; reading `order.id` afterwards (for
instance, when a FastAPI route returns the ORM object for Pydantic
response serialization) triggers an implicit refresh and crashes at runtime with
`sqlalchemy.exc.MissingGreenlet: greenlet_spawn has not been called`.
Likewise, accessing an unloaded relationship either crashes with
`MissingGreenlet` (async) or fires a hidden N+1 query storm (sync).
`lazy="raise"` turns accidental lazy loads into immediate, loud errors in
tests so every query declares its exact loading strategy.

Source: <https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html#preventing-implicit-io-when-using-asyncsession>

> Accessing the A.bs collection on newly loaded instances of A when eager loading is not in use will normally use lazy loading, which in order to succeed will usually emit IO to the database, which will fail under asyncio as no implicit IO is allowed. … The AsyncSession is configured using Session.expire_on_commit set to False, so that we may access attributes on an object subsequent to a call to AsyncSession.commit(), as in the line at the end where we access an attribute:
> — SQLAlchemy 2.0 docs

Source: <https://docs.sqlalchemy.org/en/20/errors.html#error-xd2s>

> A call to the async DBAPI was initiated outside the greenlet spawn context usually setup by the SQLAlchemy AsyncIO proxy classes. Usually this error happens when an IO was attempted in an unexpected place, using a calling pattern that does not directly provide for use of the await keyword.
> — SQLAlchemy 2.0 docs, MissingGreenlet

**How.**

```python
from sqlalchemy import ForeignKey, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, joinedload, mapped_column, relationship, selectinload

from app.models import Base


class Customer(Base):
    __tablename__ = "customer"
    id: Mapped[int] = mapped_column(primary_key=True)
    orders: Mapped[list["Order"]] = relationship(back_populates="customer", lazy="raise")


class Order(Base):
    __tablename__ = "order"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customer.id"), index=True)
    customer: Mapped[Customer] = relationship(back_populates="orders", lazy="raise")


# Created once alongside the engine (PG-001 / FAPI-071):
session_factory = async_sessionmaker(engine, expire_on_commit=False)


async def get_customer_with_orders(session: AsyncSession, customer_id: int) -> Customer | None:
    stmt = (
        select(Customer)
        .where(Customer.id == customer_id)
        .options(selectinload(Customer.orders))  # 1-to-many: separate IN query, no row multiplication
    )
    return await session.scalar(stmt)


async def get_order_with_customer(session: AsyncSession, order_id: int) -> Order | None:
    stmt = (
        select(Order)
        .where(Order.id == order_id)
        .options(joinedload(Order.customer))  # many-to-1: single LEFT OUTER JOIN
    )
    return await session.scalar(stmt)
```

Note that `joinedload()` on a 1-to-many collection duplicates parent rows
and requires `.unique()` on the result — prefer `selectinload()` for
collections and `joinedload()` for many-to-1 / 1-to-1 scalars.

**When NOT to apply.** Purely synchronous SQLAlchemy apps where `def`
routes run in threads: implicit lazy loads don't raise `MissingGreenlet`
there, though `lazy="raise"` + `selectinload` still pays off to prevent
N+1 query regressions. If another database trigger or concurrent writer
modifies server-generated columns during `COMMIT` and you need fresh
values, call `await session.refresh(obj, attribute_names=[...])` (or use
`RETURNING`) explicitly instead of turning `expire_on_commit=True` back
on. Never keep `expire_on_commit=True` on an async session whose objects
are returned past `commit()`.
