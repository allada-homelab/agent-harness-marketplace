---
type: Best-Practice Rule
title: cache_size (negative means KiB) and temp_store=MEMORY on every connection
description: Set `cache_size` (negative means KiB) and `temp_store=MEMORY` on every connection.
tags: [performance, memory]
x-bp-when: sqlite
---

**What.** Every connection runs `PRAGMA cache_size = -65536`, a 64 MiB
page cache instead of the default of about 2 MB (`-2000`), and
`PRAGMA temp_store = MEMORY`, inside `CONNECTION_PRAGMAS` (SQLITE-002).

**Why.** A negative `cache_size` sets a memory budget in KiB, independent
of page size; a positive value counts pages. A bigger cache keeps a
working set that won't fit in 2 MB out of the read path.
`temp_store = MEMORY` keeps the temporary tables and indices built for
sorts, `GROUP BY` and `DISTINCT` off disk. Neither setting is stored in
the file, so each connection sets both.

Source: <https://sqlite.org/pragma.html#pragma_cache_size>

> If the argument N is negative, then the number of cache pages is adjusted to be a number of pages that would use approximately abs(N*1024) bytes of memory based on the current page size.
> — SQLite 3.53.1 docs

> When you change the cache size using the cache_size pragma, the change only endures for the current session.
> — SQLite 3.53.1 docs

> When temp_store is MEMORY (2) temporary tables and indices are kept as if they were in pure in-memory databases.
> — SQLite 3.53.1 docs

**How.** Run both in the per-connection `CONNECTION_PRAGMAS` list from
SQLITE-002:

```python
import sqlite3

conn = sqlite3.connect("app.db", autocommit=True, timeout=5.0)
conn.execute("PRAGMA cache_size = -65536")  # 64 MiB, not pages: negative means KiB
conn.execute("PRAGMA temp_store = MEMORY")
```

**When NOT to apply.** The cache is per connection. With one writer and
four readers that's up to 320 MiB, reached as the caches fill. Size it
for the host, and leave the default for small databases or constrained
containers. `temp_store = MEMORY` can use a lot of RAM for large sorts,
and a library compiled with `SQLITE_TEMP_STORE` can override it.
