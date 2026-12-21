---
type: Best-Practice Rule
title: Invoke bats with -r when test files live in subdirectories of the path CI passes
description: Run `bats -r tests/` (or list every directory) whenever any `.bats` file sits below the directory you pass, because plain `bats <dir>` runs only its top-level files and skips the rest without an error.
tags: [bats, testing, ci]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:27:14.105083Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:14.105083Z", x-bp-against: "bats-core v1.14.0 (eb7f42f8d608)"}
sources:
  - {id: "bats-usage", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/usage.md"}
  - {id: "bats-changelog", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/CHANGELOG.md"}
---

**What.** If any `.bats` file lives below the directory passed to `bats`, the
invocation uses `-r` (`--recursive`), or names each directory explicitly.

**Why.** Without `-r`, `bats` runs only the `.bats` files at the top level of
each directory argument. It says nothing about the files it did not run, so CI
stays green while nested tests rot.

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/usage.md

> (`bats` will only execute `.bats` files at the top level of each
> directory; it will not recurse unless you specify the `-r` flag.)

Observed on `bats/bats:1.14.0` with `t/top.bats` (passing) and
`t/sub/n.bats` (a test that fails):

- `bats t`: `1..1`, `ok 1 top`, exit 0. The failing nested test never ran.
- `bats -r t`: `1..2`, `not ok 1 nested`, `ok 2 top`, exit 1.
- `bats t t/sub`: `1..2`, both tests ran (naming each directory works too).

`-r` has existed since bats 1.1.0 (bats-core CHANGELOG, 1.1.0: "The
`-r, --recursive` flag to scan directory arguments recursively for `*.bats`
files"), so it needs no version floor.

**How.**

```sh
bats -r tests/
```

Keep the plan line (`1..N`) in the CI log; a drop in `N` after a directory
move is the sign that tests stopped running.

**When NOT to apply.** A suite deliberately split into directories that CI
runs as separate steps (a fast unit directory and a slow integration
directory) names each directory in its own invocation; `-r` on the parent
would run both together. A fixtures directory that contains `.bats` files used
as test data for bats itself must stay out of a recursive run: pass the
directories you mean, or keep fixtures out of the `.bats` extension.
