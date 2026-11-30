---
type: Best-Practice Rule
title: Recreate out-of-tree state on every `start`; remove it on `stop`
description: Recreate everything outside the `.qpkg` dir on every `start` and remove it on `stop`; the root filesystem resets at boot.
tags: [filesystem]
---

**What.** Anything a package puts outside its `.qpkg` directory — symlinks in
`/usr/bin` or `/opt`, web-server include files, files in `/etc` — is created
by `start` and removed by `stop`. Nothing outside the package directory is
written once at install time and expected to persist.

**Why.** The QTS root filesystem is a RAM disk rebuilt at boot; QNAP says
default config files "are reset on every startup"
([Running your own application at startup](https://www.qnap.com/en/how-to/faq/article/running-your-own-application-at-startup),
2023-07-06). A symlink made only in `pkg_post_install` exists until the first
reboot. QNAP's QuObjects service script follows this pattern: `start` relinks
its web UI into the QTS web server's `cgi-bin/qpkg/` directory and recreates
`/var/run/swift`.

**How.**

```sh
do_start() {
    ln -sf "$QPKG_ROOT/bin/myapp" /usr/bin/myapp
    cp "$QPKG_ROOT/etc/apache-myapp.conf" /etc/default_config/apache/extra/
    ...
}
do_stop() {
    ...
    rm -f /usr/bin/myapp /etc/default_config/apache/extra/apache-myapp.conf
}
```

**When NOT to apply.** Files under `/etc/config/` persist across reboots by
design; manage those with `setcfg` and clean them up on uninstall
(QPKG-026).
