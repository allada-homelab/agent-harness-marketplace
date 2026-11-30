---
type: Best-Practice Rule
title: Never repack a vendor-signed QPKG; patch at runtime instead
description: Never repack a vendor-signed QPKG; patch its runtime files at `start` (version-keyed `.orig` backup, atomic write), verify the patch, and restore on `stop`.
tags: [supply-chain, filesystem]
x-bp-when: vendor-patch
---

**What.** To change a QNAP-signed package (such as QuObjects), do not unpack,
edit, and rebuild it. Install it unmodified, and apply the change from a
separate package (or script) at each `start`: gate on the vendor package's
version, key the `.orig` backup by version so upgrades never restore stale
bytes, write atomically via a temp file + `mv`, verify the patch landed, and
restore the original on `stop`.

**Why.** Rebuilding invalidates QNAP's signature, and App Center refuses a
tampered signature even when unsigned apps are allowed (QPKG-034). Vendor
packages also update automatically ("Install all required updates
automatically"), overwriting runtime edits — and if `.orig` is not keyed by
version, an upgrade followed by `stop` or re-patch silently overwrites the
new vendor file with the old version's backup. OneCD's
[HideThatBanner](https://github.com/OneCDOnly/HideThatBanner) is a working
example of the runtime pattern.

**How.**

```sh
apply_patch() {
    root=$(/sbin/getcfg vendorapp Install_Path -d "" -f /etc/config/qpkg.conf)
    ver=$(/sbin/getcfg vendorapp Version -d "" -f /etc/config/qpkg.conf)
    target="$root/conf/example.conf"
    backup="$target.orig.$ver"

    case "$ver" in
        1.2.3) ;;
        *) /sbin/log_tool -t1 -uSystem -p127.0.0.1 -mlocalhost \
               -a "[$QPKG_NAME] untested vendorapp $ver, skipping patch"
           return 0 ;;
    esac

    [ -f "$backup" ] || cp -p "$target" "$backup"
    tmp="$target.tmp.$$"
    sed 's/^old_value$/new_value/' "$backup" > "$tmp" || { rm -f "$tmp"; return 1; }
    if cmp -s "$tmp" "$backup"; then
        rm -f "$tmp"
        /sbin/log_tool -t2 -uSystem -p127.0.0.1 -mlocalhost \
            -a "[$QPKG_NAME] patch did not apply to vendorapp $ver"
        return 1
    fi
    mv -f "$tmp" "$target"
}

restore_patch() {
    root=$(/sbin/getcfg vendorapp Install_Path -d "" -f /etc/config/qpkg.conf)
    ver=$(/sbin/getcfg vendorapp Version -d "" -f /etc/config/qpkg.conf)
    target="$root/conf/example.conf"
    backup="$target.orig.$ver"
    [ -f "$backup" ] && mv -f "$backup" "$target"
}
```

**When NOT to apply.** When the change is large, replacing the vendor app with
an open-source one you package yourself is simpler and avoids QPKG-039.
