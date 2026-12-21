---
type: Best-Practice Rule
title: Use expand-and-contract DDL for zero-downtime rolling deploys
description: Use expand-and-contract DDL for zero-downtime rolling deploys (never drop/rename columns or rewrite column types while old replicas are running).
tags: [migrations, compatibility]
x-bp-when: alembic
generated: {by: "process:defect-fix", at: "2026-12-21T13:29:13.181960Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T13:29:13.181960Z", x-bp-against: "PostgreSQL 18 docs (2026-12-21)"}
---

**What.** During rolling deploys where old and new application code run
simultaneously against the same database, split every breaking schema
change (renaming a column, changing a column's type, dropping a column or
table, tightening a constraint) across multiple deploys using
**expand → migrate → contract**:

1. **Expand (release N):** add the new nullable column / table / index
   online (PG-015, PG-021); deploy code that writes both old and new
   (or reads with fallback).
2. **Backfill & switch (release N+1):** backfill historical rows in
   bounded batches, validate constraints (PG-021), and switch reads to the
   new column.
3. **Contract (release N+2):** once no live replica reads or writes the
   old column, drop it in a final migration.

**Why.** In a rolling deploy (Kubernetes Deployment, ECS, blue/green, or
Compose with `pre_start` per
[COMPOSE-012](../../../containers-best-practices/references/compose/COMPOSE-012--init-work-pre-start.md)),
migrations run *before* old pods terminate. Dropping or renaming a column
in one step immediately breaks every still-running old pod with
`UndefinedColumn` until rollout completes — and makes rolling back the
application deploy impossible without data loss. Rewriting a column type
(`ALTER COLUMN TYPE`) also takes an `ACCESS EXCLUSIVE` lock for the full
table rewrite.

Source: <https://www.postgresql.org/docs/18/sql-altertable.html>

> An ACCESS EXCLUSIVE lock is acquired unless explicitly noted. … When a column is added with ADD COLUMN and a non-volatile DEFAULT is specified, the default value is evaluated at the time of the statement and the result stored in the table's metadata, where it will be returned when any existing rows are accessed. … Changing the type of an existing column will normally cause the entire table and its indexes to be rewritten.
> — PostgreSQL 18 docs

**How.** Example: renaming `user.full_name` → `user.display_name` with
zero downtime:

```python
# Release 1 migration (expand): old code and new code both work.
def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.add_column("account", sa.Column("display_name", sa.Text(), nullable=True))

# Release 1 app code: writes both `full_name` and `display_name`; reads `display_name or full_name`.
# Background job: backfills `display_name = full_name` in chunks of 1,000–10,000 rows.

# Release 2 migration: validate NOT NULL via PG-021; app stops reading `full_name`.
# Release 3 migration (contract): safe once Release 1 pods are gone.
def upgrade_contract() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.drop_column("account", "full_name")
```

**When NOT to apply.** Scheduled maintenance windows where all app traffic
is stopped before migrations run, or purely additive changes (new table,
new nullable column, new column with a non-volatile `DEFAULT` — constant
`ADD COLUMN … DEFAULT` is metadata-only since PostgreSQL 11).
