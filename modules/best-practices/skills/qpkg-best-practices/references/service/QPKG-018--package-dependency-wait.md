---
type: Best-Practice Rule
title: Declare dependencies with `Dependency=` and wait for them
description: Declare package dependencies with `Dependency=` and wait for them with a bounded retry; `QPKG_RC_NUM` ordering does not hold.
tags: [dependencies, retries]
---

**What.** A package that needs another QPKG declares it in its `qpkg.conf`
entry with `Dependency=` (colon-separated), set in `pkg_post_install`. `start`
also waits, with a bounded retry, for the paths and services it needs (returning
non-zero from helpers per [QPKG-017](QPKG-017--partial-start-components.md)). Do not rely on `QPKG_RC_NUM`
for ordering.

**Why.** After a reboot QTS ignores `QPKG_RC_NUM` and renumbers packages by
their order in `qpkg.conf`, starting at 100 (QDK guide §5). Since QTS 5.2.0
packages start asynchronously, so ordering tools stopped working
([OneCD, 2025-04-26](https://community.qnap.com/t/qpkg-sortmyqpkgs/1095)). A
package that assumes its dependency is already up fails at boot and works
after a manual restart.

**How.**

```sh
# package_routines
pkg_post_install() {
    $CMD_SETCFG "$QPKG_NAME" Dependency "Entware" -f "$SYS_QPKG_CONFIG_FILE"
}

# service script, inside do_start helper
wait_for_entware() {
    i=0
    until [ -x /opt/bin/opkg ]; do
        i=$((i + 1))
        if [ "$i" -ge 60 ]; then
            echo "Entware not ready"
            return 1
        fi
        sleep 1
    done
    return 0
}
```

**When NOT to apply.** A self-contained package with no dependency on another
QPKG or on a share being mounted.
