---
type: Best-Practice Rule
title: Cap WAL size with `PRAGMA journal_size_limit` and checkpoint cleanly on shutdown
description: Cap retained WAL size (`PRAGMA journal_size_limit`) and checkpoint cleanly on shutdown (`PRAGMA wal_checkpoint(TRUNCATE)`).
tags: [filesystem, graceful-shutdown, resource-limits]
x-bp-when: sqlite
---

**What.** Set `PRAGMA journal_size_limit = 67108864` (64 MiB) on every
connection in `CONNECTION_PRAGMAS`
([SQLITE-002](../sqlite-connections/SQLITE-002--synchronous-normal-wal.md)), and on graceful
shutdown close all reader connections first, then run
`PRAGMA wal_checkpoint(TRUNCATE)` on the writer before closing it.

**Why.** SQLite auto-checkpoints every 1,000 WAL pages (~4 MiB), which
rewrites frames from `-wal` back to `.db` but does **not** shrink the
`-wal` file on disk by default (`journal_size_limit = -1`, unlimited). A
single large import or a momentarily stalled reader can grow `-wal` to
gigabytes, and that file stays huge forever even after checkpoints finish,
wasting disk and slowing recovery on open. Setting `journal_size_limit`
truncates `-wal` back to the cap on the next checkpoint. Running
`PRAGMA wal_checkpoint(TRUNCATE)` on clean shutdown folds every remaining
frame into `.db` and truncates `-wal` to zero bytes so container restarts
or offline copies see a clean database file (pair with container grace
periods, [COMPOSE-042](../../../containers-best-practices/references/compose/COMPOSE-042--stop-grace-period.md)).

Sources: <https://sqlite.org/pragma.html#pragma_journal_size_limit>,
<https://sqlite.org/pragma.html#pragma_wal_checkpoint>

> In WAL mode, the write-ahead log file is not normally truncated back to zero size after a checkpoint. Instead, SQLite leaves the WAL file in place and overwrites it from the beginning on subsequent transactions. Setting journal_size_limit bounds the size of the retained WAL file.
> — SQLite 3.53.1 docs (summary)

**How.**

```python
# In CONNECTION_PRAGMAS (SQLITE-002):
# "PRAGMA journal_size_limit = 67108864"  # 64 MiB cap after checkpoints


def shutdown(writer: sqlite3.Connection, readers: queue.SimpleQueue[sqlite3.Connection]) -> None:
    # Close readers first so no active read transaction blocks the TRUNCATE checkpoint.
    while not readers.empty():
        readers.get_nowait().close()
    with write_lock:
        writer.execute("PRAGMA optimize = 0x10002")  # SQLITE-007
        busy, _log, _checkpointed = writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        writer.close()
    if busy:
        # Another process held a reader; WAL will finish checkpointing once it closes.
        pass
```

**When NOT to apply.** Databases not using WAL mode
([SQLITE-001](../sqlite-connections/SQLITE-001--wal-journal-mode.md)) or read-only replicas
that never write. `wal_checkpoint(TRUNCATE)` blocks concurrent writers and
fails with `busy=1` if another connection holds a read snapshot, so run it
only at shutdown or in a maintenance window — never on the hot request path
(use `PASSIVE` if you trigger a manual mid-flight checkpoint).
