---
type: Best-Practice Rule
title: Set `QTS_MINI_VERSION`; set `QTS_MAX_VERSION` only for a known break
description: Set `QTS_MINI_VERSION`; set `QTS_MAX_VERSION` only for a known break.
tags: [compatibility, versioning]
---

**What.** `qpkg.cfg` sets `QTS_MINI_VERSION` to the oldest firmware you have
tested. Set `QTS_MAX_VERSION` only when a specific newer firmware is known to
break the package.

**Why.** The installer compares these against the running firmware (from
`/etc/default_config/uLinux.conf` since QDK 2.5.3) and refuses to install,
with a notification telling the user to upgrade or downgrade. Without a
minimum, the package installs on firmware where it then fails at runtime. A
speculative maximum blocks every user on the next firmware the day it ships,
even when nothing broke. QDK 2.5.1 fixed the comparison to work per segment.
On QuTS hero, note the `h5.x` version nuance in [QPKG-052](../lifecycle/QPKG-052--quts-hero-zfs.md).

**How.**

```sh
QTS_MINI_VERSION="5.0.0"
# QTS_MAX_VERSION="7.0.0"   # only after confirming a break on 7.0
```

**When NOT to apply.** Never omit the minimum; setting the maximum is the
exception this rule describes.
