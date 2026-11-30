---
type: Best-Practice Rule
title: End qbuild hook scripts with `return`, never `exit`
description: End qbuild hook scripts (setup, pre-build, post-build, teardown) with `return`, never `exit`; they are sourced.
tags: [error-handling]
x-bp-when: qbuild-hooks
---

**What.** Setup, pre-build, post-build and teardown scripts (`--setup`,
`--pre-build`, `--post-build`, `--teardown`, or `QDK_SETUP`, `QDK_PRE_BUILD`,
`QDK_POST_BUILD`, `QDK_TEARDOWN`) report failure with a non-zero `return` or
`err_msg`, and success with `return 0`. They never call `exit`. A pre-build
script that edits `qpkg.cfg` undoes the edit in its post-build script.

**Why.** `qbuild` runs these scripts with `.` (source), not as child
processes (`bin/qbuild`, QDK 2.5.3), so an `exit` ends `qbuild` itself:
remaining architectures are not built and teardown never runs (QDK 2.0
manual, "Build Scripts"). A non-zero return makes `qbuild` stop with
"pre-build script returned error". The Cookbook recipe "Different extra
architecture files shall be included" appends `QDK_EXTRA_FILE` to `qpkg.cfg`
per architecture; without the matching post-build cleanup the next
architecture's package also carries the previous one's file.

**How.**

```sh
# prebuild.sh — $1 is the architecture (empty for the generic build), $2 its dir
[ -z "$1" ] && return 0
make -C src ARCH="$1" || return 1
cp src/out/myapp "$2/bin/" || return 1
return 0
```

```sh
qbuild --strict --pre-build prebuild.sh
```

**When NOT to apply.** Per-architecture files that already exist belong in
the architecture directories (QPKG-004), which needs no hook script at all.
