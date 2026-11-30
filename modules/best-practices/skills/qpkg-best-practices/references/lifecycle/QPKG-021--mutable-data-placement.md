---
type: Best-Practice Rule
title: Keep mutable data out of shipped files
description: Keep mutable data in hook-created dirs, and data that must outlive the package on a share (guarding empty `getcfg` results), never in shipped files.
tags: [filesystem]
---

**What.** Runtime data (databases, caches, user uploads) lives in
directories created by a hook (`pkg_install` or `start`), never in files or
directories shipped in the package. Data that must survive an uninstall
lives outside `.qpkg/<name>`, normally on a share the user chooses — and
always verify that `getcfg` returned a non-empty, mounted path before using
it.

**Why.** An upgrade installs over the old version and removes shipped files
that are now obsolete; directories created by hooks are not tracked, so
upgrades leave them alone (QDK guide Cookbook, "Include a directory for
run-time data"). Uninstall deletes the whole package directory with
`rsync --delete` (QPKG-026), so data kept there is lost when the user
uninstalls, even to reinstall. If `defVolMP` is empty (e.g., volume not yet
mounted at early boot), `"$VOL/AppData/$QPKG_NAME"` silently expands to
`"/AppData/$QPKG_NAME"` on the RAM disk rootfs.

**How.**

```sh
pkg_install() {
    mkdir -p "$SYS_QPKG_DIR/data"
}
# service script: guard empty getcfg before building a share path
VOL=$(/sbin/getcfg SHARE_DEF defVolMP -d "" -f /etc/config/def_share.info)
if [ -z "$VOL" ] || [ ! -d "$VOL" ]; then
    /sbin/log_tool -t2 -uSystem -p127.0.0.1 -mlocalhost -a "[$QPKG_NAME] default volume not mounted"
    return 1
fi
DATA="$VOL/AppData/$QPKG_NAME"
```

**When NOT to apply.** Caches that are cheap to rebuild can live inside the
package directory.
