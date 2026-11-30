---
type: Best-Practice Rule
title: Guard `start`, and only `start`, with the `Enable` check
description: Guard `start` (and only `start`) with the template's `Enable` check from `qpkg.conf`.
tags: [configuration]
---

**What.** The `start` branch reads the package's `Enable` field from
`/etc/config/qpkg.conf` exactly as the QDK template does and exits when it is
not `TRUE`. No other branch checks it.

**Why.** At boot QTS runs `start` for every installed package. Without the
guard, a package the user disabled in App Center starts again after the next
reboot (QDK guide Cookbook, "A disabled service is restarted at reboot").
Putting the same check on `stop` breaks stopping, because QTS sets `Enable`
to `FALSE` before it calls `stop`.

**How.**

```sh
CONF=/etc/config/qpkg.conf
QPKG_NAME=myapp
case "$1" in
  start)
    ENABLED=$(/sbin/getcfg "$QPKG_NAME" Enable -u -d FALSE -f "$CONF")
    if [ "$ENABLED" != "TRUE" ]; then
        echo "$QPKG_NAME is disabled."
        exit 1
    fi
    do_start || exit 1
    ;;
  stop) do_stop ;;
esac
```

**When NOT to apply.** Never. Even a package that only links files must
respect the user's disable.
