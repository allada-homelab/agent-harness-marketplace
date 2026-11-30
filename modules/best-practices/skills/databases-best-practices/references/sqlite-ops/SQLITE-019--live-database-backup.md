---
type: Best-Practice Rule
title: Back up a live database with `Connection.backup()` or `VACUUM INTO`, never a file copy of a WAL database
description: Back up a live database with chunked `Connection.backup(pages=100, sleep=0.05)` (or `VACUUM INTO`) to a temp file + `os.replace()`; never copy a live WAL `.db`, and check with SQLITE-018.
tags: [filesystem, error-handling]
x-bp-when: sqlite
---

**What.** To back up a database that anything has open, use
`sqlite3.Connection.backup(dst, pages=100, sleep=0.05)` (or
`VACUUM INTO 'new-file'`) into a sibling temporary file, verify it with
SQLITE-018, and atomically move it into place with `os.replace()`. Pass an
explicit `timeout=5.0` on the connections. Don't `cp`/`shutil.copy` the
`.db` file of a WAL database, and never copy it without its `-wal` file.

**Why.** In WAL mode, committed transactions live in the `-wal` file until
a checkpoint, so the `.db` file alone is an old state. Checked live on
Python 3.14.10 / SQLite 3.53.1: after 1000 committed rows the directory held
a 4 KiB `live.db` and a 4.3 MB `live.db-wal`. `shutil.copy` of `live.db`
gave a file where `SELECT count(*) FROM t` raised `no such table: t`: the
backup looked fine and held nothing. `backup()` and `VACUUM INTO` both
returned all 1000 rows and passed `quick_check`. A copy taken during a
write can also mix old and new pages. Calling `backup(dst)` with the
default `pages=-1` copies the entire database in one step, holding a read
snapshot (and blocking writers/checkpoints if the DB is large); chunking
with `pages=100, sleep=0.05` yields between batches, and writing to a temp
file + `os.replace()` ensures a crash mid-backup never leaves a half-written
file at the destination path.

Source: <https://sqlite.org/wal.html>

> If a database file is separated from its WAL file, then transactions that were previously committed to the database might be lost, or the database file might become corrupted.
> — SQLite 3.53.1 docs

> The backup copy then might contain some old and some new content, and thus be corrupt.
> — SQLite 3.53.1 docs (howtocorrupt)

> The VACUUM INTO command is transactional in the sense that the generated output database is a consistent snapshot of the original database.
> — SQLite 3.53.1 docs

**How.**

```python
import os
import sqlite3
from contextlib import closing
from pathlib import Path


def backup_database(src_path: str | Path, dest_path: str | Path) -> None:
    src_p, dst_p = Path(src_path), Path(dest_path)
    tmp_p = dst_p.with_suffix(dst_p.suffix + ".tmp")
    tmp_p.unlink(missing_ok=True)
    try:
        with (
            # mode=ro: a missing source raises instead of creating an empty DB that
            # would pass the check below and replace the last good backup.
            closing(
                sqlite3.connect(
                    src_p.resolve().as_uri() + "?mode=ro", uri=True, autocommit=True, timeout=5.0
                )
            ) as src,
            closing(sqlite3.connect(tmp_p, autocommit=True, timeout=5.0)) as dst,
        ):
            # Chunked copy so writers/checkpoints aren't starved on large DBs.
            src.backup(dst, pages=100, sleep=0.05)
        check_database(tmp_p)  # SQLITE-018: verify before publishing
        os.replace(tmp_p, dst_p)
    except BaseException:
        tmp_p.unlink(missing_ok=True)
        raise
```

`VACUUM INTO 'backup.db'` does the same in one statement, writes a compact
file, and fails if the target exists and is not empty. `backup()` uses fewer
CPU cycles and copies incrementally.

**When NOT to apply.** A database with no open connection and no leftover
`-wal` file can be copied like any file; so can a filesystem snapshot (LVM,
ZFS) that is atomic for the whole directory. If you must copy files, copy
`.db` and `-wal` together while nothing writes.
