---
type: Best-Practice Rule
title: Log events with `log_tool` at the right level
description: Log events with `log_tool` at the right level (`-t0` info, `-t1` warning, `-t2` error).
tags: [logging]
---

**What.** User-visible events (failed start, port conflict, migration done)
go to the QTS event log with `/sbin/log_tool`, using `-t0` for information,
`-t1` for warnings and `-t2` for errors. Inside install hooks, use the QDK
helpers (`log`, `warn_log`, `err_log`).

**Why.** App Center shows only that a start failed. The event log is where a
user, and QNAP support, look first; a message only in a file under the
package directory is effectively invisible. QDK itself logs this way
(`qinstall.sh`).

**How.**

```sh
/sbin/log_tool -t1 -uSystem -p127.0.0.1 -mlocalhost -a "[$QPKG_NAME] data volume not mounted yet, retrying"
```

**When NOT to apply.** Routine per-request logging belongs in the app's own
log (QPKG-020), not the event log.
