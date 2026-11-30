---
type: Best-Practice Rule
title: Detect an upgrade from the old `Version` in `qpkg.conf`
description: Detect an upgrade in `pkg_pre_install` from the old `Version` in `qpkg.conf`; `$SYS_QPKG_DIR` already exists there.
tags: [versioning, compatibility]
---

**What.** `pkg_pre_install` decides between a fresh install and an upgrade by
reading the package's existing `Version` from `qpkg.conf` with `getcfg`: empty
means a fresh install. It does not test whether `$SYS_QPKG_DIR` exists.

**Why.** `pre_install` in `qinstall.sh` (QDK 2.5.3) runs
`mkdir -p $SYS_QPKG_DIR` before it calls `pkg_pre_install`, so inside the
hook the directory always exists and a `[ -d "$SYS_QPKG_DIR" ]` test treats
every fresh install as an upgrade. QDK makes its own check before that
`mkdir`. The service is already stopped when `pkg_pre_install` runs, so it is
the safe place to back up or migrate data before new files land.

**How.**

```sh
pkg_pre_install() {
    OLD_VER=$($CMD_GETCFG "$QPKG_NAME" Version -d "" -f "$SYS_QPKG_CONFIG_FILE")
    if [ -n "$OLD_VER" ] && [ -d "$SYS_QPKG_DIR/data" ]; then
        cp -a "$SYS_QPKG_DIR/data" "$SYS_QPKG_DIR/data.pre-$OLD_VER"
    fi
}
```

**When NOT to apply.** A package with no data and no migration has nothing to
branch on.
