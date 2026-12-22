---
type: Best-Practice Rule
title: "Load system-installed bats helper libraries with `bats_load_library` and BATS_LIB_PATH, not `load` with an install-specific path"
description: Load system-installed bats-support, bats-assert and bats-file with `bats_load_library <name>` resolved through `BATS_LIB_PATH`, never `load` with an absolute or install-prefix path.
tags: [bats, portability, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:41.890298Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:41.890298Z", x-bp-against: "bats v1.14.0 (eb7f42f8d608); bats/bats:1.14.0 image"}
sources:
  - {id: "bats-writing-tests", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md"}
  - {id: "bats-changelog", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/CHANGELOG.md"}
---

**What.** Load bats helper libraries that are installed on the system
(bats-support, bats-assert, bats-file) with `bats_load_library <name>`, which
resolves the name through `BATS_LIB_PATH`. Do not `load` them by an absolute or
install-prefix path. Libraries vendored in the repo (for example as git
submodules under `test/test_helper`) keep a relative `load`; see
[SH-038](../tooling/SH-038--bats-load-in-setup.md).

**Why.** A library's path depends on how it was installed (npm, brew, a distro
package). `load /usr/lib/bats/bats-assert/load` breaks on a runner that
installed it another way. `bats_load_library` was added in bats 1.6.0, and
`/usr/lib/bats` became the default `BATS_LIB_PATH` in 1.8.0.
Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md

> Some libraries are installed on the system, e.g. by `npm` or `brew`.
> These should not be `load`ed, as their path depends on the installation method.
> Instead, one should use `bats_load_library` together with setting
> `BATS_LIB_PATH`, a `PATH`-like colon-delimited variable.

**How.**

```bash
setup() {
  bats_load_library bats-support
  bats_load_library bats-assert
}

@test "greets" {
  run echo hi
  assert_output hi
}
```

On a runner that installs the libraries elsewhere, set the path once, for
example `export BATS_LIB_PATH=/opt/homebrew/lib:/usr/lib/bats`. Observed with
bats 1.14.0 (the `bats/bats:1.14.0` image): with `BATS_LIB_PATH` unset, the
test above printed `1..1` and `ok 1 x`, rc=0, resolving `bats-support` and
`bats-assert` from `/usr/lib/bats`. Each library needs a `load.bash` entry
point in a directory on the path, which the packaged libraries have.

**When NOT to apply.** Vendored helpers committed to the repo are found by a
relative `load`, which is already portable. A suite that must run on bats older
than 1.6 cannot use `bats_load_library`; it falls back to relative `load` of
vendored copies.
