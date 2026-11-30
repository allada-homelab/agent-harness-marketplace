---
type: Best-Practice Rule
title: Run reproducible Linux CI builds with a pinned `qnap-dev/QDK`
description: Run reproducible Linux CI builds with a pinned `qnap-dev/QDK` revision and keep NAS-only commands out of `qbuild` hooks.
tags: [ci, pinning, reproducibility]
---

**What.** Build release `.qpkg` files in Linux CI against a pinned
`qnap-dev/QDK` commit SHA (not `master`/floating tags, and not only manually
on a NAS), and keep NAS-only commands (`/sbin/getcfg`, `/sbin/log_tool`) out
of `qbuild` build-time hooks.

**Why.** Building by hand on a developer's NAS couples releases to mutable
NAS state, local `~/.qdkrc` tweaks ([QPKG-043](QPKG-043--release-options-in-repo.md)), and whatever QDK
version happens to be installed there. `qbuild` runs cleanly on standard
Linux (Ubuntu/Debian with `rsync`, `tar`, `gzip`, `python3`) when `QDK_PATH`
points to a checked-out `qnap-dev/QDK` tree, so CI can build, lint with
`shellcheck` ([QPKG-049](../service/QPKG-049--posix-sh-shellcheck.md)), verify ELF alignment
([QPKG-010](../binaries/QPKG-010--arm-elf-load-alignment.md)), and run `qbuild --query`
([QPKG-006](QPKG-006--qbuild-query-check.md)) automatically on every commit.

**How.**

```sh
# CI build script (runs on standard Linux, e.g. ubuntu-24.04)
set -eu
QDK_REF="0123456789abcdef0123456789abcdef01234567"   # pinned qnap-dev/QDK commit
git clone --depth 1 https://github.com/qnap-dev/QDK.git /tmp/qdk
git -C /tmp/qdk fetch --depth 1 origin "$QDK_REF"
git -C /tmp/qdk checkout --detach "$QDK_REF"

export PATH="/tmp/qdk/shared/bin:$PATH"
export QDK_PATH="/tmp/qdk/shared"
qbuild --strict --root ./qpkg --build-dir ./build
```

Keep `qbuild` hooks (`QDK_SETUP`, `QDK_PRE_BUILD`, `QDK_POST_BUILD`,
`QDK_TEARDOWN`) strictly portable to standard Linux tools; NAS-only commands
belong only inside runtime scripts (`shared/*.sh`, `package_routines`).

**When NOT to apply.** Packages that must be built inside QNAP's internal
signing environment still benefit from pinning QDK and keeping build hooks
NAS-independent for pre-submission CI verification.
