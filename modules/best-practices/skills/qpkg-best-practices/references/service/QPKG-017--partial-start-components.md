---
type: Best-Practice Rule
title: A `start` that finds a component running still starts the rest
description: A `start` that finds one component already running (via PID file, not global `pidof`) still starts the rest; never `exit` from a helper.
tags: [error-handling]
---

**What.** Starting is idempotent per component: each helper checks its own
PID file (`kill -0 "$(cat "$PIDFILE")"`) rather than global `pidof`, returns
`0` if already running (never `exit`), and `start` proceeds to start the
remaining components.

**Why.** `exit` inside a shell function ends the whole script. QuObjects'
`start_oss_daemon` runs `pidof oss-daemon && exit 0`, so when that daemon
survived a partial stop, `start` exits successfully without starting the
account updater, the scanner or Swift. Using global `pidof` also false-matches
processes with the same binary name running inside Container Station
containers sharing the host PID view.

**How.**

```sh
is_running() {
    [ -f "$1" ] || return 1
    pid=$(cat "$1")
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

start_api() {
    is_running "/var/run/$QPKG_NAME-api.pid" && return 0
    "$QPKG_ROOT/bin/myapp-api" >>"$LOG" 2>&1 &
    echo $! > "/var/run/$QPKG_NAME-api.pid"
}

do_start() { start_api && start_worker && start_web; }
```

**When NOT to apply.** Never. Use `exit` only in the top-level `case`.
