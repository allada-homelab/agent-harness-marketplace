---
type: Best-Practice Rule
title: Use the installer's share variables and version helpers
description: Use the installer's `SYS_*_PATH` / `get_share_path` for shares and `is_less` / `is_greater` for versions; never hard-code share paths or compare versions as strings.
tags: [filesystem, versioning]
---

**What.** In `package_routines`, find system shares with the installer's
`SYS_*_PATH` variables (`SYS_PUBLIC_PATH`, `SYS_DOWNLOAD_PATH`,
`SYS_MULTIMEDIA_PATH`, `SYS_WEB_PATH`, …) or `get_share_path SHARE VAR`,
and compare versions with `is_less`, `is_greater`, `is_equal` and the other
QDK helpers (relying on dotted numeric `QPKG_VER` per
[QPKG-002](../build/QPKG-002--qpkg-metadata-fields.md)). Never hard-code `/share/Public` or a volume
path, and never compare versions as strings.

**Why.** Share names and locations differ between NAS models, volumes and
firmware: `init_share_settings` reads the names from
`/etc/config/def_share.info` and the paths from `smb.conf`
(`qinstall.sh`), so `/share/Public` can be missing or point at another volume.
A string test such as `[ "$OLD" \< "1.10.0" ]` puts `1.9.0` after `1.10.0`; the
helpers compare the major, minor and build parts numerically (QDK 2.0 manual,
"Package Specific Installation Functions").

**How.**

```sh
pkg_pre_install() {
    get_share_path Multimedia MEDIA || err_log "Multimedia share not found"
    OLD=$($CMD_GETCFG "$QPKG_NAME" Version -d "" -f "$SYS_QPKG_CONFIG_FILE")
    [ -n "$OLD" ] && is_less "$OLD" 1.10.0 && migrate_db_v1   # migrate_db_v1: defined in package_routines
}
```

**When NOT to apply.** The service script runs outside the installer, where
these helpers do not exist; there use `getcfg` directly (QPKG-014).
