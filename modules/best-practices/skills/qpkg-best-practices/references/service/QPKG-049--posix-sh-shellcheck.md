---
type: Best-Practice Rule
title: Write scripts in BusyBox/POSIX `/bin/sh`, qualify `/sbin/`, and lint with `shellcheck`
description: Write `package_routines` and service scripts in BusyBox/POSIX `/bin/sh`, qualify `/sbin/` QNAP binaries, and lint with `shellcheck`.
tags: [linting, compatibility]
---

**What.** Write `package_routines` and `shared/<name>.sh` in POSIX `/bin/sh`
compatible with QTS's BusyBox userland (no bashisms such as `[[ ]]`, arrays,
`local` reliance outside POSIX, or GNU-only flags), qualify QNAP utilities
under `/sbin/` (`/sbin/getcfg`, `/sbin/setcfg`, `/sbin/log_tool`), and run
`shellcheck -s sh` in CI.

**Why.** QTS runs init scripts and `qinstall.sh` under `/bin/sh` with
BusyBox applets and a minimal `PATH` at boot. Bash-only syntax (`[[`,
`set -o pipefail`, process substitution `<(...)`) or GNU-only flags
(`sed -r`, `grep -P`, `readlink -f` variants on older BusyBox) pass on an
Ubuntu dev box and abort mid-boot on the NAS. Unqualified `getcfg` fails
when `/sbin` is absent from `PATH` under cron or early init.

**How.**

```sh
#!/bin/sh
set -eu

CONF=/etc/config/qpkg.conf
QPKG_NAME=myapp
QPKG_ROOT=$(/sbin/getcfg "$QPKG_NAME" Install_Path -d "" -f "$CONF")
```

In CI:

```sh
shellcheck -s sh shared/myapp.sh package_routines
```

**When NOT to apply.** Never for `shared/<name>.sh` or `package_routines`;
only a standalone helper script explicitly executed by a bundled interpreter
(such as Python) can ignore BusyBox `/bin/sh` limits.
