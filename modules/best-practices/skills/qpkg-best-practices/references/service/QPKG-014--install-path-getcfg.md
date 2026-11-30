---
type: Best-Practice Rule
title: Resolve the install dir at runtime with `getcfg`
description: Resolve the install dir at runtime with `getcfg <name> Install_Path`; never hard-code a volume path.
tags: [configuration, filesystem]
---

**What.** The service script and every runtime helper find the package
directory with `getcfg <name> Install_Path` and stop when it is missing. No
script hard-codes `/share/CACHEDEV1_DATA/.qpkg/...`.

**Why.** The package lives at `<volume>/.qpkg/<name>` on whichever volume the
user picked (QPKG-029), and users can migrate it to another volume later.
A hard-coded path works on the developer's NAS and fails, or writes to the
wrong volume, everywhere else (QDK guide §7).

**How.**

```sh
QPKG_ROOT=$(/sbin/getcfg "$QPKG_NAME" Install_Path -d "" -f /etc/config/qpkg.conf)
[ -d "$QPKG_ROOT" ] || { echo "$QPKG_NAME: install path missing"; exit 1; }
```

**When NOT to apply.** Inside `package_routines` hooks, use `$SYS_QPKG_DIR`,
which the installer sets.
