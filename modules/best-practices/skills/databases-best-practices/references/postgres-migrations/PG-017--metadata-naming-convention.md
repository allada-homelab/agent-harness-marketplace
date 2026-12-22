---
type: Best-Practice Rule
title: Configure a deterministic `MetaData(naming_convention=...)` on SQLAlchemy `DeclarativeBase`
description: Define a deterministic `MetaData(naming_convention=...)` on SQLAlchemy `DeclarativeBase` so Alembic names every constraint predictably.
tags: [schema, migrations]
x-bp-when: sqlalchemy
generated: {by: "process:defect-fix", at: "2026-12-21T13:29:12.335678Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T13:29:12.335678Z", x-bp-against: "Alembic 1.20.1 docs (2026-12-21)"}
---

**What.** Define one explicit `NAMING_CONVENTION` dictionary covering
indexes (`ix`), unique constraints (`uq`), check constraints (`ck`),
foreign keys (`fk`), and primary keys (`pk`), and attach it to
`Base.metadata = MetaData(naming_convention=NAMING_CONVENTION)` before
defining any models. Name constraints in Alembic migrations with
`op.f(...)` so they match the convention.

**Why.** Without a naming convention, PostgreSQL auto-generates constraint
names (`account_email_key`, `transfer_source_id_fkey`) while SQLAlchemy
models leave them unnamed (`None`). When you later write a migration to
drop or alter that constraint, `op.drop_constraint(None, ...)` fails,
autogenerate emits bogus drop/recreate diffs (breaking PG-004), and
constraint names can differ across environments or Postgres versions.

Source: <https://alembic.sqlalchemy.org/en/latest/naming.html>

> The name above is not something that Alembic or SQLAlchemy created; user_order_user_account_id_fkey is a naming scheme used internally by Postgresql to name constraints that are otherwise not named. … The solution to having to look up names is to make your own names.
> — Alembic docs

**How.**

```python
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
```

Give every `CheckConstraint(..., name="balance_non_negative")` an explicit
short `name=` so `%(constraint_name)s` resolves cleanly. Pair with
[PG-027](../postgres-schema-sqlalchemy/PG-027--sqlalchemy-2-declarative-style.md) and PG-004.

**When NOT to apply.** An existing production database whose constraints
were already created under Postgres's default names: adding a naming
convention retroactively makes Alembic see every existing constraint as a
diff until you either match Postgres's existing scheme or migrate the
constraint names deliberately.
