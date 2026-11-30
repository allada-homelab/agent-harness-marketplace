---
type: Best-Practice Rule
title: Set `QPKG_VOLUME_SELECT` deliberately
description: Set `QPKG_VOLUME_SELECT` deliberately so a large app does not land on the system volume.
tags: [filesystem, configuration]
---

**What.** `qpkg.cfg` sets `QPKG_VOLUME_SELECT`: `3` lets the user choose the
install volume and migrate later, `1` allows choosing at install only, `0`
installs on the default volume without asking.

**Why.** The package directory holds everything you ship and every
hook-created data dir (QPKG-021). A large package installed on the system
volume by default can fill it, and moving it later is a manual job unless
migration was allowed (QDK guide §5). QNAP's own QuObjects uses `3`.

**How.**

```sh
QPKG_VOLUME_SELECT="3"
```

**When NOT to apply.** A tiny package with no data can keep the default.
