---
type: Best-Practice Rule
title: Call `bats_require_minimum_version` in .bats files that use newer bats features
description: A .bats file that uses `run -N`, `run !` or `bats_pipe` calls `bats_require_minimum_version <version>` at the top, because on an older bats the new syntax can pass without testing anything.
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:27:14.009319Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:14.009319Z", x-bp-against: "bats-core v1.14.0 (eb7f42f8d608); bats 1.4.1, 1.5.0, 1.6.0, 1.7.0, 1.9.0 (bats/bats images)"}
sources:
  - {id: "bats-writing-tests", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md"}
  - {id: "bats-changelog", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/CHANGELOG.md"}
---

**What.** A `.bats` file that uses a feature newer than the bats it may meet
(`run -N` and `run !` need 1.5.0, `bats_pipe` needs 1.10.0) starts with
`bats_require_minimum_version <that version>`, at file scope or in
`setup_file`.

**Why.** On an older bats the new syntax may not fail; it may pass without
testing anything. The bats docs describe the risk:

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md

> Code for newer versions of Bats can be incompatible with older versions.
> In the best case this will lead to an error message and a failed test suite.
> In the worst case, the tests will pass erroneously, potentially masking a failure.

Observed with `run -1 false` and, on the `bats_pipe` row, `run bats_pipe false \| true` (no assertions after it):

| bats | no guard | `bats_require_minimum_version 1.5.0` / `1.10.0` |
|---|---|---|
| 1.4.1, 1.5.0, 1.6.0 | `run -1 false`: `ok` (silent false pass) | `setup_file failed`, `bats_require_minimum_version: command not found` (status 127) |
| 1.7.0 | `ok` plus warning `BW02: Using flags on run requires at least BATS_VERSION=1.5.0` | `ok`, no warning |
| 1.9.0 | `run -1 false`: `ok` plus `BW02`; `run bats_pipe ...`: `ok` plus `BW01` (`bats_pipe` not found, exit 127) | `bats_require_minimum_version 1.10.0`: `not ok 1 setup_file failed` |
| 1.14.0 | `ok` plus `BW02` | `ok`, no warning |

So the silent pass reproduced on bats 1.4.1 to 1.6.0 and, for `bats_pipe`,
on 1.9.0 as a warning rather than a failure. Under a guard those same runs
fail instead. `run ! true`, which must fail, reported `ok` on 1.4.1 and
`not ok` on 1.5.0 and 1.14.0. On 1.14.0, `bats_require_minimum_version 99.0.0`
makes the file fail at discovery: `not ok 1 bats-gather-tests` with
`BATS_VERSION=1.14.0 does not meet required minimum 99.0.0`.

**How.**

```bash
bats_require_minimum_version 1.5.0

@test "fails with status 3" {
  run -3 ./tool --broken
  assert_output --partial "broken"
}
```

The function itself exists only from bats 1.7.0, so on 1.5.0 and 1.6.0 the
guard fails loudly with `command not found` instead of protecting the file;
that is still a failure, not a false pass. State the project's minimum bats
in its README or CI image so the failure is not a surprise.

**When NOT to apply.** A file that uses none of the newer features, or a
project whose CI and every contributor pin one recent bats (a container image
tag or a vendored bats-core submodule), gains little from the guard. If the
tests must also run on bats older than 1.7.0, use the
[bats-backports plugin](https://github.com/bats-core/bats-backports) the
bats docs name for this case, or avoid the new syntax.
