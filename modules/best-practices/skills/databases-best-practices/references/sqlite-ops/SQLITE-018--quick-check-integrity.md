---
type: Best-Practice Rule
title: Check a database with `PRAGMA quick_check` before trusting it, and treat anything but `ok` as failure
description: Check restored, copied, or crashed databases via `Path.as_uri()` `mode=ro` with `trusted_schema = OFF`, `PRAGMA quick_check`, and `foreign_key_check`; pass only on `[("ok",)]`.
tags: [error-handling, filesystem]
x-bp-when: sqlite
---

**What.** Run `PRAGMA quick_check` (or the slower, stricter
`integrity_check`) before you trust a database you didn't just write:
a restored backup, a file copied between hosts, or the file after a
crash or a storage error. Open the file read-only via a properly encoded
`Path.resolve().as_uri()` URI, set `PRAGMA trusted_schema = OFF`
([SQLITE-020](../sqlite-connections/SQLITE-020--trusted-schema-pragma.md)) before any check, and
run `PRAGMA foreign_key_check` too. Pass only when the result is exactly
`[("ok",)]`, and treat a `sqlite3.DatabaseError` from the check as a
failure.

**Why.** Damage can sit unnoticed until a query touches the bad page.
The check finds it on purpose. Its result needs care, checked live on a
file with 600 bytes overwritten in one page. `quick_check` returned the
damage as a row of text (truthy, so `if rows:` passes), and
`integrity_check` raised `DatabaseError: database disk image is malformed`
instead of returning rows. Neither looks at foreign keys: a dangling
reference showed only in `foreign_key_check`. Building a URI with raw
`f"file:{path}?mode=ro"` breaks on paths containing `?`, `#`, `%`, or
spaces; `Path(path).resolve().as_uri()` percent-encodes them properly.

Source: <https://sqlite.org/pragma.html#pragma_integrity_check>

> If pragma integrity_check finds no errors, a single row with the value 'ok' is returned.
> — SQLite 3.53.1 docs

> PRAGMA integrity_check does not find FOREIGN KEY errors. Use the PRAGMA foreign_key_check command to find errors in FOREIGN KEY constraints.
> — SQLite 3.53.1 docs

> PRAGMA quick_check runs in O(N) time whereas PRAGMA integrity_check requires O(NlogN) time where N is the total number of rows in the database.
> — SQLite 3.53.1 docs

**How.**

```python
import sqlite3
from pathlib import Path


def check_database(path: str | Path) -> None:
    uri = f"{Path(path).resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, autocommit=True, timeout=5.0)
    try:
        conn.execute("PRAGMA trusted_schema = OFF")  # SQLITE-020: untrusted file
        result = conn.execute("PRAGMA quick_check").fetchall()
        if result != [("ok",)]:
            raise RuntimeError(f"{path}: quick_check failed: {result[:5]!r}")
        dangling = conn.execute("PRAGMA foreign_key_check").fetchall()
        if dangling:
            raise RuntimeError(f"{path}: foreign key violations: {dangling[:5]!r}")
    except sqlite3.DatabaseError as exc:
        raise RuntimeError(f"{path}: database is damaged: {exc}") from exc
    finally:
        conn.close()
```

**When NOT to apply.** Not on every open of a large database: even
`quick_check` reads every page, so a startup check on a multi-gigabyte
file costs real time. Keep it for restores, copies, crash recovery and
scheduled checks. `quick_check` skips `UNIQUE` and index-content checks;
run `integrity_check` when you can afford O(N log N).
