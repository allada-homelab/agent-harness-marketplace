---
type: Best-Practice Rule
title: Declare requirements and conflicts in `QPKG_REQUIRE` / `QPKG_CONFLICT`
description: Declare QPKG requirements and conflicts in `QPKG_REQUIRE` / `QPKG_CONFLICT`; a requirement counts only when installed and enabled.
tags: [dependencies]
---

**What.** A package that needs another QPKG installed and enabled, or that
must not coexist with one, says so in `qpkg.cfg` with `QPKG_REQUIRE` and
`QPKG_CONFLICT` instead of a hand-written check. Each entry is a package name
with an optional comparison (`=`, `!=`, `<`, `>`, `<=`, `>=`) and version;
entries are comma-separated. `|` separates alternatives inside one
`QPKG_REQUIRE` entry and is not allowed in `QPKG_CONFLICT`. Set
`QPKG_REQUIRE_MSG` when the raw list would read badly in the error.

**Why.** `check_requirements` in `qinstall.sh` evaluates both fields before
`pkg_pre_install` runs, so an unmet requirement stops the install before the
old service is stopped or any file is written, and the user gets a QTS
notification naming the missing package. A requirement counts only when the
package is installed **and** enabled (`is_qpkg_enabled`), so a disabled
dependency fails the check too. A hand-rolled test in a later hook runs after
the old version was already stopped. The `OPT/<name>` form from the QDK 2.0
manual and Cookbook ("QPKG depends on Optware packages") installs Optware
packages, which is dead (QPKG-007).

**How.**

```sh
# qpkg.cfg
QPKG_REQUIRE="Entware >= 1.0, nginx | apache"
QPKG_REQUIRE_MSG="Entware 1.0 or later, and either nginx or Apache"
QPKG_CONFLICT="myapp-legacy"
```

**When NOT to apply.** A dependency that is not a QPKG (a mounted share, a
firmware feature) goes in `pkg_check_requirement` (QPKG-046). Start-order
needs are `Dependency=` (QPKG-018), a separate field QTS reads.
