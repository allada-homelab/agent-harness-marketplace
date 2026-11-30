---
type: Best-Practice Rule
title: Uninstall removes exactly what the package added
description: Uninstall removes exactly what the package added outside its `.qpkg` dir (including reloading `crond`), and says whether user data survives.
tags: [filesystem]
---

**What.** The `remove` branch (QPKG-013) and `PKG_*_REMOVE` blocks undo every
change the package made outside its directory: cron lines (reloading `crond`
per [QPKG-032](../integration/QPKG-032--persistent-cron-entries.md)), `/etc/config` entries, web-server
includes, symlinks. They leave user data on shares alone, and the package
documents whether data survives an uninstall.

**Why.** `.uninstall.sh` itself removes only the package directory, its
`/etc/init.d` link, the `QS*`/`QK*` rc links and its icons (`qinstall.sh`).
Anything else stays on the NAS and can break the next install or another
package. Editing `/etc/config/crontab` without restarting `crond.sh` leaves
the deleted job scheduled in memory until the next reboot. QuObjects appends
an `Include` to the system Apache config and has to strip it again on remove.
Deleting a share the user put data on is unrecoverable.

**How.**

```sh
PKG_POST_REMOVE="{
    sed -i '/myapp-job/d' /etc/config/crontab && crontab /etc/config/crontab && /etc/init.d/crond.sh restart
    rm -f /etc/config/myapp.conf   # shipped from the build tree's config/ dir
}"
```

**When NOT to apply.** Never. Even a package that touches nothing outside
its directory should state that in its docs.
