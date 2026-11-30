---
type: Best-Practice Rule
title: "Choose idiomatic Postgres column types: `TIMESTAMPTZ`, `NUMERIC`, `TEXT`, `IDENTITY`, `JSONB`, and `uuidv7()`"
description: "Choose idiomatic Postgres column types: `TIMESTAMPTZ`, `NUMERIC` for money/decimals, `TEXT` over `VARCHAR(N)`, `GENERATED ALWAYS AS IDENTITY` over `SERIAL`, `JSONB` over `JSON`, and `uuidv7()` on PG 18+."
tags: [schema, sql]
x-bp-when: postgres
---

**What.** Pick PostgreSQL's idiomatic column types in new schemas:

- **`TIMESTAMPTZ` (`DateTime(timezone=True)`):** never bare `TIMESTAMP`
  without time zone (pair with UTC-aware Python datetimes,
  [PY-073](../../../python-best-practices/references/packaging/PY-073--datetime-now-utc.md)).
- **`NUMERIC(p, s)` (or integer minor units):** never `FLOAT` / `REAL` /
  `DOUBLE PRECISION` for money or exact decimals.
- **`TEXT`:** prefer `TEXT` (with a `CHECK (length(col) <= N)` if a limit
  is a business rule) over arbitrary `VARCHAR(255)`; Postgres stores them
  identically, and changing a `VARCHAR(N)` limit is unnecessary churn.
- **`GENERATED ALWAYS AS IDENTITY` (`Identity(always=True)`):** standard
  SQL replacement for legacy `SERIAL` / `BIGSERIAL` (and prefer `BIGINT`
  for tables that can exceed 2 billion inserts/rollbacks).
- **`JSONB`:** never `JSON` (binary storage, indexable with GIN,
  deduplicates keys, avoids re-parsing on every access).
- **UUID primary keys:** prefer PostgreSQL 18's native `uuidv7()` (or
  application-generated UUIDv7) over random `gen_random_uuid()` (UUIDv4)
  when UUIDs are indexed in high-write B-trees.

**Why.** `TIMESTAMP WITHOUT TIME ZONE` silently shifts values whenever a
session or host changes `TimeZone`. IEEE-754 floats lose precision on base-10
currency (`0.1 + 0.2 != 0.3`). Legacy `SERIAL` creates awkward sequence
permission quirks and is non-standard SQL compared to `IDENTITY`. Plain
`JSON` re-parses text on every query and cannot be GIN-indexed. Random
UUIDv4 primary keys scatter inserts across random B-tree leaf pages,
causing page splits, write amplification, and buffer-cache thrashing;
time-ordered UUIDv7 appends sequentially like an integer ID while keeping
globally unique, unguessable identifiers.

Sources: <https://wiki.postgresql.org/wiki/Don't_Do_This>,
<https://www.postgresql.org/docs/18/functions-uuid.html>

> There is no performance difference among character varying(n), character(n), and text. In most situations text or character varying should be used instead.
> — PostgreSQL 18 docs

**How.**

```python
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Identity, Numeric, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class Invoice(Base):
    __tablename__ = "invoice"
    __table_args__ = (
        CheckConstraint("length(code) <= 64", name="code_length"),
        CheckConstraint("amount >= 0", name="amount_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # Or on PostgreSQL 18+ for externally visible UUID primary keys:
    public_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), server_default=text("uuidv7()"), unique=True
    )
    code: Mapped[str] = mapped_column(Text)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

**When NOT to apply.** Plain `JSON` is only justified when preserving exact
input key order, whitespace, or duplicate keys is a hard requirement (e.g.
verifying a raw webhook signature). Wall-clock local times ("every day at
09:00 America/New_York") store a local `TIMESTAMP` *paired* with an IANA
zone name column. On PostgreSQL <18 without `uuidv7()`, generate UUIDv7 in
Python (Python 3.14+ `uuid.uuid7()` or `uuid6`) instead of calling
`uuidv7()` in SQL.
