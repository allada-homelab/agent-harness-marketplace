---
type: Best-Practice Rule
title: In bats, never pipe `run`; wrap the pipeline in `bats_pipe`, `bash -c` or a function
description: Never write `run cmd | filter` in a bats test, because the pipe is parsed outside `run` and the filter sees no input; use `run bats_pipe cmd \| filter`, `run bash -c '...'` or `run <function>`.
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:27:13.704240Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:13.704240Z", x-bp-against: "bats-core v1.14.0 (eb7f42f8d608); bats 1.10.0 and 1.9.0 (images bats/bats:1.10.0, bats/bats:1.9.0)"}
sources:
  - {id: "bats-writing-tests", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md"}
  - {id: "bats-changelog", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/CHANGELOG.md"}
---

**What.** Do not write `run cmd | filter` in a bats test. Put the pipeline
inside the thing `run` executes: `run bats_pipe cmd \| filter` (bats 1.10+),
`run bash -c 'cmd | filter'`, or a small function that holds the pipeline and
`run function_name`. Then assert on `$status` and `$output` as usual.

**Why.** Bash parses the `|` before `run` is called, so `run` captures only
`cmd`'s output into `$output` (it prints nothing to the pipe) and the filter
receives empty input. The test then reports whatever the filter does with no
input, which is often success.

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md

> Don't fool yourself with pipes when using `run`. Bash parses the pipe outside of `run`, not internal to its command.

> Here, `jq` receives no input (which is captured by `run`), 
> executes no filters, and always succeeds, so the test does not work as 
> expected.

Observed on `bats/bats:1.14.0`, and the same on 1.10.0 and 1.9.0, with
`nobad() { ! grep -q bad; }`:

- `run printf 'bad\n' | nobad` with no further assertion: `ok`. The output
  contains `bad` and the "no bad output" check passed anyway, because
  `nobad` never saw it.
- `run false | true`: `ok`; the failing command is invisible.
- `run bats_pipe printf 'bad\n' \| nobad` then `[ "$status" -eq 1 ]`: `ok`
  (the filter ran inside `run` and failed as it should).
- `run bash -c "printf 'bad\n' | { ! grep -q bad; }"` and `run check` for a
  function `check` holding the pipeline: both reported status 1 on 1.9.0 and
  1.14.0.
- On bats 1.9.0, `run bats_pipe ... \| ...` is `bats_pipe: command not found`
  (status 127), reported as warning `BW01` and failing only because of the
  following assertion. `bats_pipe` was added in 1.10.0 (bats-core CHANGELOG,
  1.10.0: "add `bats_pipe` helper function for `run` that executes `\|` as
  pipes").

**How.**

```bash
@test "exactly one ERROR line" {
  run bats_pipe printf 'ok\nERROR x\n' \| grep -c ERROR
  assert_success
  assert_output 1
}

# the same check, working on older bats too
errors_in_log() { printf 'ok\nERROR x\n' | grep -c ERROR; }
@test "exactly one ERROR line (function form)" {
  run errors_in_log
  assert_success
  assert_output 1
}
```

Both forms passed on 1.14.0 and 1.10.0 (with `bats_load_library bats-support`
and `bats-assert` in `setup`). Use `\|`, not `|`: the bats docs say `bats_pipe`
with no `\|` "will always fail; this is intended to catch typos". Add
`bats_require_minimum_version 1.10.0`
([SH-039](SH-039--bats-require-minimum-version.md)) to a file that uses
`bats_pipe`.

**When NOT to apply.** A pipeline with no `run` in it is ordinary bash and
needs no wrapper, but remember that a plain `false | true` line passes unless
the test sets `pipefail` (observed: `ok` without it, `not ok` with
`set -o pipefail` in the test). The rule is about putting `run` to the left of
a `|`; it does not stop you using `run` on a command that itself contains a
pipe inside quotes or a function.
