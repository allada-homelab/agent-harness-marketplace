---
type: Best-Practice Rule
title: Build with `qbuild --strict`
description: Build with `qbuild --strict` (or `QDK_STRICT="TRUE"` in `qpkg.cfg`) so metadata warnings fail the build.
tags: [packaging, linting]
---

**What.** Release and CI builds enforce strict mode — either by setting
`QDK_STRICT="TRUE"` in `qpkg.cfg` (recommended, per [QPKG-043](QPKG-043--release-options-in-repo.md))
or by passing `qbuild --strict` in the checked-in build script — so every
`qbuild` warning fails the build.

**Why.** Without strict mode, real defects are warnings that scroll past: a
missing `QPKG_SERVICE_PROGRAM`, a truncated name or version (QPKG-002), or a
`QPKG_CONFIG` file missing from the tree. The package builds and only fails
later on a NAS (QDK guide §5, §9).

**How.**

```sh
# Preferred: checked into qpkg.cfg so every invocation inherits it (QPKG-043)
QDK_STRICT="TRUE"
```

```sh
# Or explicitly on the command line in CI:
qbuild --strict --build-dir build
```

**When NOT to apply.** Local throwaway builds while scaffolding may skip it.
Keep it on for anything a user installs.
