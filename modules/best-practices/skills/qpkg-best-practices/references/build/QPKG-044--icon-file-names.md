---
type: Best-Practice Rule
title: Name icons `<QPKG_NAME>.gif`, `_80.gif` and `_gray.gif`
description: Name icons `<QPKG_NAME>.gif` (64×64), `_gray.gif` (64×64) and `_80.gif` (80×80); other names are silently dropped.
tags: [packaging]
---

**What.** The `icons/` directory holds exactly `${QPKG_NAME}.gif` (64×64,
shown when enabled), `${QPKG_NAME}_gray.gif` (64×64, shown when disabled) and
`${QPKG_NAME}_80.gif` (80×80, the details dialog). `.png` with the same base
names is also accepted.

**Why.** `add_icons` in `bin/qbuild` copies only files with those exact
names; anything else in `icons/` is silently skipped, and the package
installs with QDK's default icons. Because the names include `QPKG_NAME`,
renaming the package without renaming the icons drops them the same way.
Sizes are from the QDK 2.0 manual (`QDK_DATA_DIR_ICONS`).

**How.**

```sh
ls icons/
# myapp.gif  myapp_80.gif  myapp_gray.gif
file icons/* | grep -E '64 x 64|80 x 80'
```

**When NOT to apply.** A command-line-only package that never appears in App
Center's list can accept the defaults.
