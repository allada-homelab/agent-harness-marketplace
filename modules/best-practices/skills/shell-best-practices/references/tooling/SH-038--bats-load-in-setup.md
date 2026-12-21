---
type: Best-Practice Rule
title: In bats, load helpers and scripts under test inside setup() with exact filenames
description: Load bats helper libraries and `source` the script under test inside `setup()` (or `setup_file` when it needs them), never at file scope, and pass `load` the exact filename instead of relying on its implicit `.bash` search.
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:29:40.645746Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:13.914227Z", x-bp-against: "bats-core v1.14.0 (eb7f42f8d608)"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:29:40.645746Z", x-bp-against: "wording only, no behavior change"}
sources:
  - {id: "bats-faq", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/faq.rst"}
  - {id: "bats-writing-tests", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md"}
---

**What.** In a `.bats` file, call `load` and `source` inside `setup()`, not at
the top of the file: `load 'test_helper/bats-support/load.bash'`, then
`load 'test_helper/bats-assert/load.bash'`, then
`source "$BATS_TEST_DIRNAME/../script.sh"`. A library that `setup_file` itself
uses is loaded again inside `setup_file`, because `setup()` runs after it.
Give `load` the exact filename, extension included.

**Why.** bats evaluates a test file's top level once to find the tests and
again for each test, so an error at file scope breaks discovery for the whole
file rather than one test.

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/faq.rst

> You can simply `source <your>.sh` files. However, be aware that `source`ing files with errors outside of any function (or inside `setup_file`) will trip up bats
> and lead to hard to diagnose errors.
> Therefore, it is safest to only `source` inside `setup` or the test functions themselves.

On `load` and extensions:

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md

> For backwards compatibility `load` first searches for a file ending in
> `.bash` (e.g. `load test_helper` searches for `test_helper.bash` before
> it looks for `test_helper`). This behaviour is deprecated and subject to
> change, please use exact filenames instead.

Observed on `bats/bats:1.14.0`, with a library whose last line is `exit 7`
and a file of two tests:

- `source` at file scope: the run printed `1..1` and a single
  `not ok 1 bats-gather-tests` pointing at the `source` line; neither test
  was listed.
- The same `source` inside `setup()`: `1..2`, `not ok 1 one`, `not ok 2 two`,
  each pointing at `setup`. The tests are counted and the failure names the
  failing step.
- A function loaded in `setup()` and called from `setup_file`: `setup_file
  failed` with `assert_equal: command not found` (status 127). Loading again
  inside `setup_file` fixed it.
- With both `ext/h` and `ext/h.bash` present, `load 'ext/h'` defined the
  function from `h.bash`, so the name without an extension picks a different
  file than it appears to.
- Loading bats-assert before bats-support worked in both orders: the
  functions only call each other when an assertion fails, so the order caused
  no failure that could be reproduced. The FAQ still comments "this is required
  by bats-assert!" for bats-support, and the missing-library case breaks
  (see [SH-037](SH-037--bats-assert-library.md)). Keep the documented order
  (support, then assert).

**How.**

```bash
setup() {
  load 'test_helper/bats-support/load.bash'
  load 'test_helper/bats-assert/load.bash'
  source "$BATS_TEST_DIRNAME/../bin/greet.sh"
}

# only when setup_file itself needs a helper
setup_file() {
  load 'test_helper/bats-support/load.bash'
  load 'test_helper/bats-assert/load.bash'
  assert [ -d "$BATS_FILE_TMPDIR" ]
}
```

A script under test that must not run its `main` when sourced follows
[SH-001](../structure/SH-001--sourced-libraries-not-executable.md) and
[SH-004](../structure/SH-004--main-function-layout.md). Other file-scope
commands are the subject of
[SH-005](../structure/SH-005--bats-no-file-scope-commands.md); libraries that
come from the system rather than the repository use
[SH-028](../portability/SH-028--bats-load-library.md).

**When NOT to apply.** A function that only defines a helper used by many
tests (no `source`, no command that can fail) may sit at file scope; that is
plain definition, not loading. A `source` that cannot fail and has no side
effects, such as a file of constants, is lower risk at file scope, but the
tests it feeds still see it re-evaluated for every test.
