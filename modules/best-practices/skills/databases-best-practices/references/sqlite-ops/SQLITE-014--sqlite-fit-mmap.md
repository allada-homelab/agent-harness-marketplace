---
type: Best-Practice Rule
title: Know when not to use SQLite (network filesystems, many hosts or writers), and leave mmap_size off unless measured
description: Know when not to use SQLite (network filesystems, many hosts or writers); leave `mmap_size` off unless measured.
tags: [filesystem, performance]
x-bp-when: sqlite
---

**What.** Don't put this design on network filesystems (NFS, SMB), on a
database that several machines write to, or under sustained write
concurrency beyond one writer at a time — use PostgreSQL
([`postgres-connections/`](../postgres-connections/index.md)) instead. Leave
`mmap_size` at its default of off, on purpose.

**Why.** SQLite's locking relies on the filesystem, and many network
filesystems implement locking incorrectly, which lets two clients write
the same pages and corrupt the file. WAL also needs shared memory, so
every process has to be on one host (<https://sqlite.org/wal.html>).
SQLite runs one writer at a time, however many connections are open.
Memory-mapped I/O can speed up reads, but an I/O error on a mapped page
arrives as a signal (SIGBUS) that crashes the process, instead of an
error code, and it isn't always faster
(<https://sqlite.org/mmap.html>).

Source: <https://sqlite.org/whentouse.html>

> A good rule of thumb is to avoid using SQLite in situations where the same database will be accessed directly (without an intervening application server) and simultaneously from many computers over a network.
> — SQLite 3.53.1 docs

> SQLite supports an unlimited number of simultaneous readers, but it will only allow one writer at any instant in time.
> — SQLite 3.53.1 docs

**How.** Record the decision next to `CONNECTION_PRAGMAS`
([SQLITE-002](../sqlite-connections/SQLITE-002--synchronous-normal-wal.md)), and leave `mmap_size`
out:

```python
# Not set: PRAGMA mmap_size. An I/O error on a mapped page becomes SIGBUS instead of an
# error code, and the read speed-up depends on the platform; measure before turning it on.
# Not supported: network filesystems, several hosts, or more than one writer at a time;
# those need a client/server database such as PostgreSQL (see PG-001).
```

**When NOT to apply.** One host, one process or a few, where writes are
short and a queue of writers is acceptable (an app's local store, a
service's job queue, a cache, read-mostly websites): that's where SQLite
fits, and this design is built for it. Turn `mmap_size` on only after
measuring a read-heavy workload, on an OS known to have a unified buffer
cache.
