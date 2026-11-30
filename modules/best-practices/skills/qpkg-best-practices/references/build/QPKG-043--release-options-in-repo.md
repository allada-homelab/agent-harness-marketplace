---
type: Best-Practice Rule
title: Keep the release `qbuild` options in the repository
description: Keep the release `qbuild` options in the repository (`QDK_*` in `qpkg.cfg`), not typed per build or kept only in the per-user `.qdkrc`.
tags: [configuration, reproducibility]
---

**What.** The options a release build needs (`QDK_STRICT="TRUE"`, excludes,
build scripts, build dir) live in the repository: as `QDK_*` variables in
`qpkg.cfg`, or in one checked-in build script CI runs. A `~/.qdkrc` section
(`qbuild -s <section>`) is for options specific to one machine.

**Why.** Options typed by hand on every build get forgotten, and the package
built without `--strict` or the excludes still installs ([QPKG-003](QPKG-003--qbuild-strict.md),
[QPKG-042](QPKG-042--archive-excludes.md)). The Cookbook recipe "Same options have to be repeated
at every build" moves them to a `~/.qdkrc` section, but that file is per user
and absent in CI, so two builders of the same commit get different packages.
`qbuild` sources `qpkg.cfg` after it parses its options (`bin/qbuild`), so
`QDK_*` values set there apply to every build and override both `~/.qdkrc`
and the command line (QDK 2.0 manual, "QDK Variables"). Put only values no
build should change there.

**How.**

```sh
# qpkg.cfg
QDK_STRICT="TRUE"
QDK_BUILD_DIR="build"
QDK_RSYNC_EXCLUDE="--exclude=.git --exclude=tests/"
```

```ini
# ~/.qdkrc — per-machine only
[myapp]
QDK_ROOT_DIR=/share/dev/myapp
```

**When NOT to apply.** One-off experimental builds can pass options on the
command line (if not overridden by `qpkg.cfg`).
