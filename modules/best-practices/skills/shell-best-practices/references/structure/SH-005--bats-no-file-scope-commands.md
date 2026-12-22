---
type: Best-Practice Rule
title: Keep commands and printing out of .bats file scope
description: Put no commands or output in a .bats file outside `@test`, `setup*` and `teardown*` functions; bats evaluates the file several times and file-scope output lands in the TAP stream.
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:11.977844Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:11.977844Z", x-bp-against: "bats-core v1.14.0 (eb7f42f8d608)"}
sources:
  - {id: "bats-writing-tests", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md"}
---

**What.** A `.bats` file contains no commands and prints nothing outside its
`@test` blocks and its `setup*` / `teardown*` functions. Put preparation in
`setup_file` or `setup`.

**Why.** Bats evaluates a test file many times, so file-scope code runs many
times and its output is not captured by the formatter. A file-scope `>&3`
fails because file descriptor 3 is not open there.
Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md

> In general you should avoid code outside tests, because each test file will be evaluated many times.

> You should avoid printing in free code: Due to the multiple executions
> contexts (`setup_file`, multiple `@test`s)  of test files, output
> will be printed more than once.

**How.** Observed on bats 1.14.0: a file with `echo x >> count` and
`echo hello` at file scope and two tests ran the `echo` 4 times (not the
documented n+1 = 3) and printed `hello` unprefixed inside the TAP stream; a
file-scope `echo err >&3` aborted collection with `not ok 1 bats-gather-tests`
and `3: Bad file descriptor`.

```bash
setup_file() {
  export WORK="$BATS_FILE_TMPDIR/work"
  mkdir -p "$WORK"
}

@test "a" { [ -d "$WORK" ]; }
```

**When NOT to apply.** A dependency check that must fail fast is the
documented exception, for example
`command -v tr >/dev/null || { echo "tr missing" >&2; exit 1; }` at file
scope. Function definitions at file scope are also fine because they print
nothing.
