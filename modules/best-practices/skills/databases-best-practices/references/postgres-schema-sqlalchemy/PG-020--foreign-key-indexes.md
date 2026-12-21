---
type: Best-Practice Rule
title: Index every foreign-key column explicitly
description: Index every foreign-key column explicitly (PostgreSQL never auto-indexes FKs).
tags: [sql, performance]
x-bp-when: postgres
generated: {by: "process:defect-fix", at: "2026-12-21T13:29:12.621421Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T13:29:12.621421Z", x-bp-against: "PostgreSQL 18 docs (2026-12-21)"}
---

**What.** Declare an explicit index (`index=True` on `mapped_column`, or
a named `Index(...)` / `op.create_index(...)`) on every foreign-key column
(or ensure it is the leading column of a composite index or primary key).

**Why.** PostgreSQL automatically creates indexes for `PRIMARY KEY` and
`UNIQUE` constraints, **not** for `FOREIGN KEY` constraints. Without an
index on the referencing column, deleting or updating a parent row forces
PostgreSQL to take a full sequential scan of the child table to verify
referential integrity (or execute `ON DELETE CASCADE`) while holding row
locks — turning a single-row parent delete into a table-wide stall. Child
joins (`WHERE order.customer_id = :id`) degrade to sequential scans too.

Source: <https://www.postgresql.org/docs/18/ddl-constraints.html#DDL-CONSTRAINTS-FK>

> A foreign key must reference columns that either are a primary key or form a unique constraint, or are columns from a non-partial unique index. … Since a DELETE of a row from the referenced table or an UPDATE of a referenced column will require a scan of the referencing table for rows matching the old value, it is often a good idea to index the referencing columns too. Because this is not always needed, and there are many choices available on how to index, the declaration of a foreign key constraint does not automatically create an index on the referencing columns.
> — PostgreSQL 18 docs

**How.**

```python
from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class Order(Base):
    __tablename__ = "order"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Single-column FK: index=True emits ix_order_customer_id via PG-017 naming convention.
    customer_id: Mapped[int] = mapped_column(ForeignKey("customer.id"), index=True)
    created_at: Mapped[datetime]

    # Or, when queries filter by (customer_id, created_at), a composite index
    # with customer_id FIRST satisfies both the FK lookup and the query.
    __table_args__ = (Index("ix_order_customer_created", "customer_id", "created_at"),)
```

On an existing live table, add the missing FK index with
`CREATE INDEX CONCURRENTLY`
([PG-015](../postgres-migrations/PG-015--create-index-concurrently.md)).

**When NOT to apply.** When the foreign-key column is already the leading
column of a composite `PRIMARY KEY`, `UNIQUE` constraint, or composite
`Index` (don't add a redundant single-column index on top), or when the
referencing table is tiny (a handful of rows) and never scanned at scale.
