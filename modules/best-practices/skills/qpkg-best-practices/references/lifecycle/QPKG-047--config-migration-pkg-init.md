---
type: Best-Practice Rule
title: Migrate a changed shipped config in `pkg_init` with `set_qpkg_config`
description: Migrate a changed shipped config in `pkg_init` and record its new MD5 with `set_qpkg_config`, so the user's file is not replaced and saved as `.qdksave`.
tags: [configuration, compatibility]
x-bp-when: config-files
---

**What.** When a new version changes a config file listed in `QPKG_CONFIG`
([QPKG-022](QPKG-022--config-files-upgrade-keep.md)) and the user may have edited the old one, `pkg_init`
applies the needed change to the installed file (idempotently) and records
the new shipped file's MD5 with `set_qpkg_config FILE MD5`.

**Why.** At upgrade, QDK keeps an installed config only when the user never
edited it, or when the old and new shipped files are identical. Otherwise it
replaces the user's file with the new default and saves theirs as
`.qdksave`, so the user's settings silently stop applying (QDK 2.0 manual,
`QPKG_CONFIG`; Cookbook, ".qdksave files are created at upgrade"). Recording
the new MD5 tells the installer the installed file is current. It must happen
in `pkg_init`, before `store_config` compares checksums (QPKG-046).

**How.**

```sh
pkg_init() {
    f="$SYS_QPKG_DIR/etc/myapp.conf"
    [ -f "$f" ] || return 0
    $CMD_GREP -q '^max_upload=' "$f" || $CMD_ECHO 'max_upload=512M' >> "$f"
    set_qpkg_config etc/myapp.conf 6d7fce9fee47aa94118b5b6e47267f03   # md5 of the new shipped file
}
```

Compute the MD5 in the build (`md5sum shared/etc/myapp.conf`) and substitute
it in a pre-build script (QPKG-041) so it cannot go stale.

**When NOT to apply.** When the new default should replace the user's file,
let QDK do it and tell users in the release notes to compare with
`.qdksave`.
