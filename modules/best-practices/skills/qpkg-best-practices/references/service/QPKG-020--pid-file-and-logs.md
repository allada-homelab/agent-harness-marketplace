---
type: Best-Practice Rule
title: Keep the PID file in `/var/run` and logs on a data volume
description: Keep the PID file in `/var/run` and logs on a data volume, with a size cap (rotating before launch or via daemon reopen/copytruncate).
tags: [logging, filesystem]
---

**What.** The PID file goes in `/var/run/<name>.pid`. Logs go under the
package or data directory on a volume, with a size cap or rotation the
package implements itself — rotating **before** launching the daemon (or via
daemon log-reopen / `copytruncate`) so an open file descriptor does not keep
writing to the renamed file.

**Why.** `/var/run` is cleared at boot, so a stale PID never survives a
reboot. The root filesystem is a small RAM disk (QPKG-015): logs written
under `/var/log` or `/tmp` vanish at reboot, when you need them most, and an
unbounded log there can fill RAM. No built-in QTS rotation for QPKG logs is
documented, so an uncapped log on a volume grows forever. Running `mv "$LOG"
"$LOG.1"` while a daemon already holds `$LOG` open moves the directory entry
without changing the open fd — the daemon keeps growing `$LOG.1` indefinitely.

**How.**

```sh
PIDFILE="/var/run/$QPKG_NAME.pid"
LOG="$QPKG_ROOT/log/$QPKG_NAME.log"
mkdir -p "$QPKG_ROOT/log"

# Rotate BEFORE starting the daemon (no process holds $LOG open yet):
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 10485760 ]; then
    mv -f "$LOG" "$LOG.1"
fi
```

If rotating via cron while the daemon is running, signal the daemon to reopen
its log file (`SIGHUP`/`SIGUSR1`) or copy-and-truncate (`cp "$LOG" "$LOG.1"
&& : > "$LOG"`).

**When NOT to apply.** A daemon with its own built-in size-capped rotating
log writer only needs the log directory created.
