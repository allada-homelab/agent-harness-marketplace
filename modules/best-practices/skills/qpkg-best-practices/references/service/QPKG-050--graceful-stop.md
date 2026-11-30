---
type: Best-Practice Rule
title: Implement graceful `stop` with `SIGTERM`, bounded wait, `SIGKILL`, and PID cleanup
description: "Implement graceful `stop`: send `SIGTERM`, wait under a bounded timeout, escalate to `SIGKILL` only if still alive, and remove the PID file."
tags: [graceful-shutdown, signals]
---

**What.** `do_stop` reads the PID from `/var/run/<name>.pid`, sends
`SIGTERM`, polls `kill -0` under a bounded timeout (matching the second
number in `QPKG_TIMEOUT`), escalates to `SIGKILL` only if the process is
still alive, and always removes the PID file.

**Why.** Calling `kill -9` immediately corrupts embedded databases (SQLite,
BoltDB, Badger) and skips flush handlers. Conversely, sending bare `kill`
without waiting lets `restart` launch a second instance while the first still
holds the port or DB lock (causing `restart` to fail under QPKG-030), and
leaving a stale PID file breaks idempotent `start` checks (QPKG-017).

**How.**

```sh
do_stop() {
    PIDFILE="/var/run/$QPKG_NAME.pid"
    if [ ! -f "$PIDFILE" ]; then
        return 0
    fi
    pid=$(cat "$PIDFILE")
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
        kill -TERM "$pid" 2>/dev/null || true
        i=0
        while kill -0 "$pid" 2>/dev/null; do
            i=$((i + 1))
            if [ "$i" -ge 30 ]; then
                kill -KILL "$pid" 2>/dev/null || true
                break
            fi
            sleep 1
        done
    fi
    rm -f "$PIDFILE"
}
```

**When NOT to apply.** A package with no long-running daemon (symlinks or
cron-only scripts) has no process to signal, though `stop` still cleans up
out-of-tree runtime state (QPKG-015).
