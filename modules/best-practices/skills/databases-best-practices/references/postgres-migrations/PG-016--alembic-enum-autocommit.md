---
type: Best-Practice Rule
title: Add enum values in an Alembic autocommit block and use them only after it
description: Add an enum value with `ALTER TYPE … ADD VALUE` inside Alembic's `autocommit_block()` and use it only after the block; downgrades cannot drop it.
tags: [migrations, schema]
x-bp-when: alembic
---

**What.** A migration that runs `ALTER TYPE … ADD VALUE` wraps it in
`op.get_context().autocommit_block()`. Statements that use the new value
(`UPDATE`, `INSERT`, a `DEFAULT`, an index predicate) come after the
block, so they run in a new transaction. Use `IF NOT EXISTS` so a rerun
after a failure is safe.

**Why.** PostgreSQL lets `ADD VALUE` run in a transaction block, but the
value is unusable until that transaction commits. Alembic runs a migration
in one transaction, so a migration that adds a value and then uses it fails
midway. Checked live on PostgreSQL 18.7 with Alembic 1.20.1: `ALTER TYPE
state ADD VALUE 'archived'` followed by `UPDATE job SET s = 'archived'` in
the same migration transaction raised `UnsafeNewEnumValueUsage: unsafe use
of new value "archived" of enum type state`. A column `DEFAULT` or a plain
`SELECT` hit the same error (`HINT: New enum values must be committed
before they can be used.`). With the `ALTER TYPE` inside `autocommit_block()`
and the `UPDATE` after it, the migration ran and the row held `archived`.

Sources: <https://www.postgresql.org/docs/18/sql-altertype.html>,
<https://www.postgresql.org/docs/18/datatype-enum.html> ("Existing values cannot be removed from an enum type"),
<https://alembic.sqlalchemy.org/en/latest/api/runtime.html#alembic.runtime.migration.MigrationContext.autocommit_block>

> If ALTER TYPE ... ADD VALUE (the form that adds a new value to an enum type) is executed inside a transaction block, the new value cannot be used until after the transaction has been committed.
> — PostgreSQL 18.7 docs

> As is necessary, the database transaction preceding the block is unconditionally committed.
> — Alembic 1.20.1 docs

**How.**

```python
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE state ADD VALUE IF NOT EXISTS 'archived'")
    # a new transaction: the value is usable now
    op.execute("UPDATE job SET s = 'archived' WHERE finished_at < now() - interval '90 days'")


def downgrade() -> None:
    raise NotImplementedError("PostgreSQL cannot drop an enum value")
```

As in PG-015, the block commits the migration transaction, so keep the
`ADD VALUE` in its own migration file, use `transaction_per_migration=True`
with a session-level advisory lock (PG-003), and adjust PG-005's downgrade
target to stop at this revision.

**When NOT to apply.** If the migration only adds the value and nothing in
it uses the value, plain `ALTER TYPE … ADD VALUE` in the migration
transaction is fine (PG12+). Enum values cannot be dropped; to remove or
reorder values, create a new type and migrate the column. If a value set
changes often, a lookup table with a foreign key (or `TEXT` + `CHECK`
constraint) avoids the whole problem.
