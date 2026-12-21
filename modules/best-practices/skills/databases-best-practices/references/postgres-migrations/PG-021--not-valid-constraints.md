---
type: Best-Practice Rule
title: "Add constraints on live tables in two steps: `ADD CONSTRAINT … NOT VALID` then `VALIDATE CONSTRAINT`"
description: "Add `CHECK` and `FOREIGN KEY` constraints to live tables in two online steps: `ADD CONSTRAINT … NOT VALID`, then `VALIDATE CONSTRAINT`."
tags: [migrations, schema]
x-bp-when: postgres
generated: {by: "process:defect-fix", at: "2026-12-21T13:29:12.766262Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T13:29:12.766262Z", x-bp-against: "PostgreSQL 18 docs (2026-12-21)"}
---

**What.** When adding a `CHECK` or `FOREIGN KEY` constraint to a live,
populated table, add it with `NOT VALID` first (after `SET LOCAL lock_timeout`,
[PG-014](../postgres-connections/PG-014--postgres-timeouts.md)), then run
`ALTER TABLE … VALIDATE CONSTRAINT` in a separate transaction — a separate
migration, since Alembic runs each `upgrade()` in one transaction on Postgres.
Never run a single-step `ALTER TABLE … ADD CONSTRAINT` on a busy table.

**Why.** A plain `ADD CONSTRAINT` acquires an `ACCESS EXCLUSIVE` lock
(blocking all reads *and* writes) for the entire duration of the full-table
validation scan. On a large table, that turns a routine migration into a
full outage. Adding the constraint `NOT VALID` still takes `ACCESS EXCLUSIVE`
but only for milliseconds (metadata update; all *new* writes are enforced
immediately without scanning existing rows). The subsequent
`VALIDATE CONSTRAINT` scans existing rows under a `SHARE UPDATE EXCLUSIVE`
lock, which allows concurrent `SELECT`, `INSERT`, `UPDATE`, and `DELETE`.

Source: <https://www.postgresql.org/docs/18/sql-altertable.html>

> But if the NOT VALID option is used, this potentially-lengthy scan is skipped. … Hence, validation acquires only a SHARE UPDATE EXCLUSIVE lock on the table being altered.
> — PostgreSQL 18 docs

**How.**

Two migrations, so the `ACCESS EXCLUSIVE` lock from step 1 is released at
its commit before the step 2 scan starts. In one transaction it would be held
through the scan:

```python
# versions/0042_add_balance_check.py
from alembic import op


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    # Fast metadata-only lock; enforces all new/updated rows immediately.
    op.execute(
        "ALTER TABLE account ADD CONSTRAINT ck_account_balance_non_negative "
        "CHECK (balance >= 0) NOT VALID"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_account_balance_non_negative"), "account", type_="check")
```

```python
# versions/0043_validate_balance_check.py (down_revision = "0042")
from alembic import op


def upgrade() -> None:
    # Scans existing rows under SHARE UPDATE EXCLUSIVE (reads & writes continue).
    op.execute(
        "ALTER TABLE account VALIDATE CONSTRAINT ck_account_balance_non_negative"
    )


def downgrade() -> None:
    pass  # a validated constraint needs no undo; 0042's downgrade drops it
```

To promote a column to `NOT NULL` online on PostgreSQL ≤17, add a
`CHECK (col IS NOT NULL) NOT VALID`, validate it, then run `SET NOT NULL`
(Postgres skips the table scan when a valid `NOT NULL` check constraint
already proves it) and drop the check constraint. (PostgreSQL 18 adds
native `NOT NULL NOT VALID`.)

**When NOT to apply.** Brand-new tables created in the same migration, or
tiny tables where a full scan completes in a few milliseconds — a single
`ADD CONSTRAINT` is simpler there. `UNIQUE` constraints cannot use
`NOT VALID`; build them online by creating a `UNIQUE INDEX CONCURRENTLY`
(PG-015) and attaching it with `ALTER TABLE … ADD CONSTRAINT … UNIQUE USING INDEX`.
