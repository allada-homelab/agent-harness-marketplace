---
type: Best-Practice Rule
title: Know that a fresh install is enabled and started
description: A fresh install is enabled and started by default; set `SYS_QPKG_SERVICE_ENABLED=FALSE` when the service needs setup first.
tags: [configuration]
---

**What.** Expect a fresh install to be enabled and started immediately. A
package that needs setup before its first start (credentials, a chosen data
path) sets `SYS_QPKG_SERVICE_ENABLED="FALSE"` in a hook for fresh installs,
and asks the user to enable it after setup.

**Why.** The QDK guide (§7) says a fresh install is disabled by default, but
the code does the opposite: `get_qpkg_status` reads `Enable` with a default of
`TRUE`, and `set_qpkg_status` then enables and starts the package
(`qinstall.sh`, QDK 2.5.3). A package written to the guide starts with no
configuration on first install.

**How.**

```sh
pkg_pre_install() {
    # get_qpkg_status already ran; set_qpkg_status reads this after the hooks
    [ -n "$($CMD_GETCFG "$QPKG_NAME" Version -d "" -f "$SYS_QPKG_CONFIG_FILE")" ] ||
        SYS_QPKG_SERVICE_ENABLED="FALSE"
}
```

**When NOT to apply.** A package that starts safely with defaults, as most
should, can keep the default.
