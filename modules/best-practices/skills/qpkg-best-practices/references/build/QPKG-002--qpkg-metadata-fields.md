---
type: Best-Practice Rule
title: Set `QPKG_NAME` and `QPKG_VER` with no whitespace, and set `QPKG_AUTHOR`
description: Set `QPKG_NAME` (≤20 chars) and `QPKG_VER` (≤10 chars, dotted numeric) with no whitespace, and give `QPKG_AUTHOR` a value; a space in the author is kept.
tags: [packaging, versioning]
generated: {by: "agent:claude-code", at: "2026-12-01T21:26:30.986293Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-01T21:26:30.986293Z", x-bp-against: "QDK 2.5.3 (qnap-dev/QDK v2.5.3 shared/bin/qbuild)"}
sources:
  - {id: "qbuild", resource: "https://github.com/qnap-dev/QDK/blob/v2.5.3/shared/bin/qbuild"}
---

**What.** Every `qpkg.cfg` sets `QPKG_NAME` (at most 20 characters),
`QPKG_VER` (at most 10 characters, dotted numeric such as `1.4.2`) and
`QPKG_AUTHOR`. The name and the version contain no whitespace; the author may
(`QPKG_AUTHOR="Jane Doe"` is fine).

**Why.** `qbuild` refuses to build without them. A name or version with a
space is cut at the first space with only a warning; the author is only
checked for a value (QDK 2.5.3 `shared/bin/qbuild`, lines 1278, 1288 and
1303). The package's 100-byte binary tail stores the version in a
10-character field: QDK 2.5.1 truncated longer versions, which made App Center report updates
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
