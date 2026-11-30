---
type: Best-Practice Rule
title: Abort an install with `err_log`
description: Abort an install with `err_log`, never `exit` or a return code.
tags: [error-handling]
---

**What.** A hook that must stop the install or upgrade calls
`err_log "message"`. It never calls `exit` and never relies on a non-zero
return.

**Why.** Hook return values are discarded (QDK guide §6). `err_log` writes
the message to the system log, shows it in the web UI, restores the backed-up
config and aborts. An `exit` inside a hook can leave a half-installed package
with no message to the user.

**How.**

```sh
pkg_check_requirement() {
    [ "$(getconf PAGESIZE)" -le 65536 ] || err_log "unsupported kernel page size"
}
```

**When NOT to apply.** Never for aborting. A hook that only wants to warn
logs with `log_tool` (QPKG-031) and returns.
