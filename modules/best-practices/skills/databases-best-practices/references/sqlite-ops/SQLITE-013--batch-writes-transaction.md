---
type: Best-Practice Rule
title: Batch many writes into one transaction (executemany)
description: Batch many writes into one transaction (`executemany`).
tags: [performance]
x-bp-when: sqlite
---

**What.** Insert any number of rows with one `executemany` inside one
write transaction. A duplicate anywhere in the batch rolls back every
row.

**Why.** Every transaction pays a fixed cost at commit: taking and
releasing locks, appending the commit to the WAL, and, with
`synchronous = FULL`, an fsync. A statement outside `BEGIN` is its own
transaction, so a loop of single inserts pays that cost once per row. A
3,000-row benchmark (SQLite 3.53.1, local disk): defaults with a commit
per row, 151 rows/s. WAL with `synchronous = FULL`, 619. WAL with
`NORMAL`, 18,173. WAL with `NORMAL` and one `executemany` transaction,
1,425,256, which is 78× the commit-per-row rate with the same settings
and 9,467× the defaults. Absolute numbers depend on the disk; the ratios
are what carry over. The batch is also atomic.

Source: <https://sqlite.org/fasterthanfs.html>

> to get the most performance out of SQLite, you should group as much database interaction as possible within a single transaction.
> — SQLite 3.53.1 docs

**How.** `write()` is the `BEGIN IMMEDIATE` context manager from
[SQLITE-005](../sqlite-connections/SQLITE-005--begin-immediate-writes.md):

```python
from collections.abc import Iterable


def open_accounts(accounts: Iterable[tuple[str, int]]) -> int:
    with write() as conn:  # one BEGIN ... COMMIT around every row
        return conn.executemany(
            "INSERT INTO account (name, balance) VALUES (?, ?)", accounts
        ).rowcount
```

**When NOT to apply.** A long write transaction holds the only write lock
for as long as it runs, so other writers wait (up to `busy_timeout`) and
the WAL grows until the next checkpoint. Split huge imports into chunks
of a few thousand rows. Rows that have to commit independently, where
one failure mustn't discard the others, need their own transactions or
savepoints.
