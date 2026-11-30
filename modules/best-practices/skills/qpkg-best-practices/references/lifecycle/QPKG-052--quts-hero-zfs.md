---
type: Best-Practice Rule
title: Account for QuTS hero (ZFS) differences
description: "Account for QuTS hero (ZFS) differences: `/share/ZFS*_DATA` paths, `h5.x` firmware versioning, and cross-dataset `mv` copy overhead."
tags: [compatibility, filesystem]
---

**What.** Do not assume ext4/LVM volume names (`/share/CACHEDEV*_DATA`),
single-filesystem `mv` between shares, or plain numeric `uLinux.conf`
firmware strings on QuTS hero. Resolve paths through `getcfg` / `smb.conf`,
keep atomic temp files in the destination directory, and verify
`QTS_MINI_VERSION` behavior against QuTS hero (`h5.x` / `h6.x`) firmware.

**Why.** QuTS hero mounts every shared folder as its own ZFS dataset under
`/share/ZFS<id>_DATA/<ShareName>` rather than sharing one `/share/CACHEDEV1_DATA`
filesystem. Hard-coding `CACHEDEV1_DATA` fails outright; `mv` from
`$QPKG_ROOT/tmp` into a share crosses ZFS dataset boundaries, turning an
atomic rename into a non-atomic copy-and-delete (and breaking hard links).
Additionally, QuTS hero reports firmware versions prefixed with `h` (e.g.,
`h5.2.0`) in `/etc/default_config/uLinux.conf`; QDK strips leading letters
when comparing `QTS_MINI_VERSION`, but custom version checks in
`package_routines` or service scripts break if they assume a bare digit.

**How.**

```sh
# Detect QuTS hero vs QTS when behavior must branch
FW_VER=$(/sbin/getcfg System Version -d "" -f /etc/default_config/uLinux.conf)
IS_HERO=$(/sbin/getcfg System "QTS_Hero" -d "FALSE" -f /etc/default_config/uLinux.conf)

# Resolve share paths dynamically — works on both /share/CACHEDEV*_DATA and /share/ZFS*_DATA
SHARE_PATH=$(/sbin/getcfg AppData path -d "" -f /etc/config/smb.conf)
[ -n "$SHARE_PATH" ] && [ -d "$SHARE_PATH" ] || return 1

# Keep atomic rename temp files in the SAME dataset/directory as the target
tmp="$SHARE_PATH/.state.tmp.$$"
write_state > "$tmp" && mv -f "$tmp" "$SHARE_PATH/state.json"
```

**When NOT to apply.** Packages explicitly restricted to QTS-only models and
never installed on QuTS hero; even then, resolving paths via `getcfg` and
keeping temp files beside their targets is already cleaner on QTS.
