---
type: Best-Practice Rule
title: Build indexes on live tables with CREATE INDEX CONCURRENTLY in an Alembic autocommit block, and rebuild an INVALID one
description: Index live tables with `CREATE INDEX CONCURRENTLY` inside Alembic's `autocommit_block()`; drop any leftover `INVALID` index first, never `IF NOT EXISTS`.
tags: [migrations, performance]
x-bp-when: alembic
---

**What.** A migration that indexes a table the app is writing uses
`op.create_index(..., postgresql_concurrently=True)` inside
`op.get_context().autocommit_block()`. Before creating, it drops any
leftover index of the same name (`if_exists=True`, also concurrently).
It never uses `IF NOT EXISTS`.

**Why.** A plain `CREATE INDEX` "locks out writes (but not reads) on the
table until it's done", and on a large table that is an outage.
`CONCURRENTLY` avoids that, at a cost. It can't run in a transaction
(`CREATE INDEX CONCURRENTLY cannot run inside a transaction block`), which
is why the autocommit block is needed. And a failure doesn't roll back
cleanly: it "will fail but leave behind an 'invalid' index", which queries
ignore but writes still maintain. Checked live on PostgreSQL 18.6 with
Alembic 1.20.1:

- A unique build over duplicate data failed and left `ix_item_sku` with
  `indisvalid = f`. `alembic_version` stayed at the previous revision.
- A retry with `CREATE … CONCURRENTLY IF NOT EXISTS` printed
  `relation "ix_item_sku" already exists, skipping` and reported success,
  but the index was still invalid.
- The drop-then-create migration below rebuilt it valid on retry.

The autocommit block also commits the migration transaction — which
releases a transaction-scoped advisory lock, so pair it with PG-003's
session-level `pg_advisory_lock`.

Sources: <https://www.postgresql.org/docs/18/sql-createindex.html#SQL-CREATEINDEX-CONCURRENTLY>,
<https://alembic.sqlalchemy.org/en/latest/api/runtime.html#alembic.runtime.migration.MigrationContext.autocommit_block>

> Another difference is that a regular CREATE INDEX command can be performed within a transaction block, but CREATE INDEX CONCURRENTLY cannot.
> — PostgreSQL 18.6 docs

> The recommended recovery method in such cases is to drop the index and try again to perform CREATE INDEX CONCURRENTLY.
> — PostgreSQL 18.6 docs

> As is necessary, the database transaction preceding the block is unconditionally committed.
> — Alembic 1.20.1 docs

**How.**

```python
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    # CONCURRENTLY can't run in a transaction; this commits everything before it.
    with op.get_context().autocommit_block():
        # A failed earlier attempt leaves an INVALID index; IF NOT EXISTS would keep it.
        op.drop_index("ix_item_sku", table_name="item", postgresql_concurrently=True, if_exists=True)
        op.create_index("ix_item_sku", "item", ["sku"], unique=True, postgresql_concurrently=True)


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index("ix_item_sku", table_name="item", postgresql_concurrently=True)
```

Keep each concurrent index in its own migration file. Alembic recommends
`transaction_per_migration=True` for apps with autocommit blocks; PG-003
shows how to keep the advisory lock held across them. Find leftovers with
`SELECT indexrelid::regclass FROM pg_index WHERE NOT indisvalid`.

**When NOT to apply.** Tables created in the same migration, or small
tables the app isn't writing yet: a plain `CREATE INDEX` inside the
migration transaction is simpler and rolls back cleanly. The concurrent
build "takes significantly longer to complete" and waits for every
transaction that might use the table, so one long-open transaction
([PG-023](../postgres-connections/PG-023--no-transaction-across-network-io.md)) stalls it. Partitioned tables
don't support it directly; build per partition and `ATTACH`.
