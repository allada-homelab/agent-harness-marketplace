---
type: Best-Practice Rule
title: Implement `start`, `stop`, `restart` and `remove`
description: Implement `start`, `stop`, `restart` and `remove`; uninstall calls `stop` then `remove`.
tags: [packaging]
---

**What.** The service script handles `start`, `stop`, `restart` and
`remove`, prints usage and exits non-zero for anything else. `restart` is
`stop` followed by `start`. `remove` undoes what `start` set up outside the
package directory.

**Why.** The generated `.uninstall.sh` runs `<script> stop`, then
`<script> remove`, then waits 5 s before deleting the package directory
(`qinstall.sh`). A script without `remove` leaves its out-of-tree state
behind on uninstall (QPKG-026).

**How.**

```sh
  restart) "$0" stop; "$0" start ;;
  remove)  rm -f /usr/bin/myapp ;;
  *) echo "Usage: $0 {start|stop|restart|remove}"; exit 1 ;;
```

**When NOT to apply.** Never. `status` is a useful addition, not a
replacement.
