---
type: Best-Practice Rule
title: Set `QPKG_NAME`, `QPKG_VER` and `QPKG_AUTHOR` with no whitespace
description: Set `QPKG_NAME` (≤20 chars), `QPKG_VER` (≤10 chars, dotted numeric) and `QPKG_AUTHOR` with no whitespace.
tags: [packaging, versioning]
---

**What.** Every `qpkg.cfg` sets `QPKG_NAME` (at most 20 characters),
`QPKG_VER` (at most 10 characters, dotted numeric such as `1.4.2`) and
`QPKG_AUTHOR`. None of them contains whitespace.

**Why.** `qbuild` refuses to build without them. A value with a space is
silently cut at the first space with only a warning (QDK guide §5). The
package's 100-byte binary tail stores the version in a 10-character field:
QDK 2.5.1 truncated longer versions, which made App Center report updates
such as `0.1.1.2101 -> 0.1.1`, and 2.5.2 reverted that. The QDK helpers
`is_less` / `is_greater` ([QPKG-048](../lifecycle/QPKG-048--share-paths-version-helpers.md)) compare dotted
numeric segments, so a version such as `1.4.2-beta` sorts unpredictably.

**How.**

```sh
# qpkg.cfg
QPKG_NAME="myapp"
QPKG_VER="1.4.2"
QPKG_AUTHOR="example"
QPKG_DISPLAY_NAME="My App"   # free text for the UI belongs here, not in QPKG_NAME
```

**When NOT to apply.** Never. These fields are the package's identity in
`qpkg.conf` and App Center.
