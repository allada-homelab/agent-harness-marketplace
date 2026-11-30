---
type: Best-Practice Rule
title: "`start` returns success only after the service answers"
description: "`start` returns success only after the service answers: PID alive and port polled under a bounded timeout, killing the daemon on timeout rather than leaving a bare `&`."
tags: [health-checks, timeouts]
---

**What.** `start` launches the daemon, records its PID, then polls the
process and its port or health endpoint until it answers or a bounded timeout
passes. On failure or timeout, kill the backgrounded daemon, remove the PID
file, and `return 1` from the helper ([QPKG-017](QPKG-017--partial-start-components.md)) so the top-level
`start` branch exits non-zero. Never end in a bare background `&` and report
success. `QPKG_TIMEOUT` covers the wait.

**Why.** App Center shows a package as running when `start` exits 0. A start
that backgrounds the daemon and returns reports success even when the daemon
dies a second later on a bad config or a busy port, and the user sees a
"running" package that serves nothing. Leaving an unresponsive daemon running
after a timeout leaks a zombie/orphan process that blocks the port on the
next retry. App Center service actions also have a default timeout (OneCD's
[IncreaseTimeouts](https://github.com/OneCDOnly/IncreaseTimeouts) raises it),
so the wait must be bounded.

**How.**

```sh
# qpkg.cfg: QPKG_TIMEOUT="120,60"   (start,stop seconds)
start_daemon() {
    PIDFILE="/var/run/$QPKG_NAME.pid"
    "$QPKG_ROOT/bin/myapp" --config "$QPKG_ROOT/etc/myapp.conf" >>"$LOG" 2>&1 &
    pid=$!
    echo "$pid" > "$PIDFILE"
    i=0
    until curl --silent --fail --max-time 1 "http://127.0.0.1:$PORT/health" >/dev/null; do
        if ! kill -0 "$pid" 2>/dev/null; then
            rm -f "$PIDFILE"
            echo "$QPKG_NAME died"
            return 1
        fi
        i=$((i + 1))
        if [ "$i" -ge 90 ]; then
            kill "$pid" 2>/dev/null || true
            rm -f "$PIDFILE"
            echo "$QPKG_NAME: no answer in 90 s"
            return 1
        fi
        sleep 1
    done
    return 0
}
```

**When NOT to apply.** A package with no long-running process (a CLI tool,
a set of symlinks) has nothing to poll.
