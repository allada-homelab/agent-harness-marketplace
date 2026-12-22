---
type: Best-Practice Rule
title: Set `QPKG_VOLUME_SELECT` deliberately
description: Set `QPKG_VOLUME_SELECT` deliberately so a large app does not land on the system volume.
tags: [filesystem, configuration]
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:00.663002Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:00.663002Z", x-bp-against: "qnap-dev/QDK v2.5.4"}
sources:
  - {id: "qdk-guide", resource: "https://github.com/qnap-dev/QDK/blob/v2.5.4/docs/QDK-Developer-Guide.md"}
---

**What.** `qpkg.cfg` sets `QPKG_VOLUME_SELECT`: `3` lets the user choose the
install volume and migrate later, `2` allows migrating to a selected volume only,
`1` allows choosing at install only, `4` allows choosing at install without a
default volume, `0` installs on the default volume without asking (QTS 4.2.1+).

**Why.** The package directory holds everything you ship and every
hook-created data dir (QPKG-021). A large package installed on the system
volume by default can fill it, and moving it later is a manual job unless
migration was allowed (QDK guide §5). QNAP's own QuObjects uses `3`.

**How.**

```sh
QPKG_VOLUME_SELECT="3"
```

**When NOT to apply.** A tiny package with no data can keep the default.
