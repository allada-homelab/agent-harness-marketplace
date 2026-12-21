---
type: Best-Practice Rule
title: "In bats tests, assert failure with `run !` and never a bare `! command`"
description: "Assert that a command fails with `run ! cmd` (bats 1.5+) or `! cmd || false`, because a bare `! cmd` that is not the test's last line never fails the test."
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:04.157403Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:04.157403Z", x-bp-against: "bats-core 1.14.0 (eb7f42f8d608)"}
sources:
  - {id: "bats-gotchas", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/gotchas.rst"}
  - {id: "bats-writing-tests", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md"}
---

**What.** In `.bats` files, assert that a command fails with `run ! cmd`, or with `! cmd || false` on bats older than 1.5. Never write a bare `! cmd` line in a test.

**Why.** Bash does not trigger errexit for a negated command, and bats relies on errexit to fail a test. A bare `! cmd` therefore passes silently unless it is the last command, where its status becomes the test's. Observed on bats 1.14.0: `! true` followed by `true` gave `ok`; `! true || false` failed the test; `run ! true` failed it with `expected nonzero exit code!`; `run ! false` passed.

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/gotchas.rst

> Bash deliberately excludes negated return values from causing a pipeline to exit (see bash's `-e` option). Use `run !` on Bats 1.5.0 and above. For older bats versions, use one of `! x || false` or `run` with `[ $status != 0 ]`.

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md

> will only fail the test if it is the last command and thereby determines the test function's exit code.

**How.**

```bash
@test "rejects a missing file" {
  bats_require_minimum_version 1.5.0
  run ! ./tool --input /nonexistent
  [[ ${output} == *"no such file"* ]]
}
```

`run !` needs `bats_require_minimum_version 1.5.0` before it, otherwise bats prints a warning ([SH-039](../tooling/SH-039--bats-require-minimum-version.md)). `run !` fails the test when the command succeeds, and `$output` is still captured when it fails as expected.

**When NOT to apply.** A negation that is the final command of the test body, whose status already becomes the test result. Use `run -1 cmd` or `run -N cmd` when a specific exit status is the assertion.
