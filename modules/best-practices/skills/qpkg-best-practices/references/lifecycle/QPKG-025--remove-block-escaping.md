---
type: Best-Practice Rule
title: Escape runtime values in `PKG_*_REMOVE` blocks
description: Escape runtime values in `PKG_*_REMOVE` blocks as `\$VAR`; they are expanded at build time.
tags: [error-handling, packaging]
---

**What.** Inside `PKG_PRE_REMOVE`, `PKG_MAIN_REMOVE` and `PKG_POST_REMOVE`,
every variable or command meant to run at uninstall time is escaped as
`\$VAR` or `\$(cmd)`.

**Why.** These blocks are expanded when the package is built and written into
`.uninstall.sh` (QDK guide §6). An unescaped `$QPKG_ROOT` or `$(getcfg ...)`
is frozen to the build host's value, so the uninstall runs against the wrong
path or deletes nothing.

**How.**

```sh
PKG_POST_REMOVE="{
    rm -f \$(/sbin/getcfg SHARE_DEF defVolMP -f /etc/config/def_share.info)/.myapp-cache
}"
```

**When NOT to apply.** Values that really are fixed at build time (the
package name) may stay unescaped.
