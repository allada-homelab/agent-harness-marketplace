---
type: Best-Practice Rule
title: Don't use `run` for functions whose variable side effects the test asserts
description: Call a function directly, not through bats `run`, when the test asserts on variables it sets; use `run` only to assert on `$status`, `$output` or `$lines`.
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:12.193436Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:12.193436Z", x-bp-against: "bats-core v1.14.0 (eb7f42f8d608)"}
sources:
  - {id: "bats-gotchas", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/gotchas.rst"}
---

**What.** When a bats test asserts on shell variables that a function sets,
call the function directly. Use `run` only when the assertions are on
`$status`, `$output` or `$lines`.

**Why.** `run` executes its command in a subshell, so the function's variable
changes are lost and the assertion reads the old value. If the variable
already held the expected value, the test passes without the function having
done anything.
Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/gotchas.rst

> The `run` function executes its command in a subshell which means the changes to variables won't be available in the calling shell.

**How.** Observed on bats 1.14.0 with `f() { V=set; }`:

```bash
@test "fails: run hides the change" { V=; run f; [ "$V" = set ]; }   # not ok
@test "passes: direct call"        { V=; f;     [ "$V" = set ]; }   # ok
@test "false pass"                 { V=set; run f; [ "$V" = set ]; } # ok, proves nothing
```

Observed on 1.14.0: a direct call that returns non-zero fails the test on the
spot (`failed with status 3`); to assert on a failing function and its
variables, capture the status with `f || status=$?` instead of `run`.

**When NOT to apply.** Use `run` when the test asserts on the exit status or
captured output, which is what it is for, and for a function that
calls `exit`: called directly it ends the test with `failed with status 4`,
while `run g; [ "$status" = 4 ]` passed. Check that function's state through
a file or its output.
