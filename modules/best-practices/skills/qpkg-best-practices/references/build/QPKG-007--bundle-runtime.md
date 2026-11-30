---
type: Best-Practice Rule
title: Bundle your runtime; never require QNAP's language QPKGs
description: Bundle your runtime; never require QNAP's Python, Python3, JRE or MariaDB QPKGs, or Optware.
tags: [dependencies, compatibility]
---

**What.** Ship the interpreter or runtime your app needs inside the package,
or require Entware. Do not put QNAP's `Python`, `Python3`, `JRE` or `MariaDB`
QPKGs in `QPKG_REQUIRE`, and do not depend on Optware.

**Why.** Optware has been unsupported since QTS 4.2.0 (QDK README). The QTS
6.1.0 Public Beta release notes (2026-10-13) say 6.1.0 no longer supports the
Python, Python3, JRE and MariaDB packages, so a `QPKG_REQUIRE` on them stops
the install. QNAP's own QuObjects ships its own Python 3.11 inside the
package for the same reason.

**How.**

```text
x86_64/python/        # a relocatable interpreter built for the target
shared/myapp.sh       # PATH="$QPKG_ROOT/python/bin:$PATH"
```

A static binary (QPKG-008) avoids the question entirely.

**When NOT to apply.** A package that is an add-on for another QPKG (a plugin
for a specific app) should declare that app in `QPKG_REQUIRE`.
