---
type: Best-Practice Rule
title: In bats, assert with bats-assert helpers rather than raw `[ ]` on `$status` and `$output`
description: After `run`, use bats-assert's `assert_success`, `assert_failure`, `assert_output` and `assert_line` instead of `[ "$status" -eq 0 ]` or `[ "$output" = ... ]`, because only the helpers print the output on failure.
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:27:13.808289Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:13.808289Z", x-bp-against: "bats-core v1.14.0 (eb7f42f8d608)"}
sources:
  - {id: "bats-faq", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/faq.rst"}
---

**What.** After `run`, check results with bats-assert's `assert_success`,
`assert_failure [status]`, `assert_output` and `assert_line`, loaded together
with bats-support. Do not compare `$status` or `$output` with a raw `[ ]`.

**Why.** A raw comparison fails with only the command text, so a red CI test
cannot be diagnosed without a rerun. The helpers print what the command
returned. bats-core's FAQ says so:

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/faq.rst

> Because the former will print the output when the test fails while the latter won't.
> Similarly, you should use `assert_success`/`assert_failure` instead of `[ "$status" -eq 0 ]` for return code checks.

Observed on `bats/bats:1.14.0` with `greet() { echo actual; return 3; }`:

- `run greet; [ "$status" -eq 0 ]` failed with only
  `` `[ "$status" -eq 0 ]' failed ``, and `[ "$output" = expected ]` likewise:
  neither shows the status or the output.
- `assert_success` failed with `-- command failed -- status : 3 output :
  actual`.
- `assert_output expected` failed with `-- output differs -- expected :
  expected actual : actual`.
- `assert_failure 3` and `assert_line --index 0 actual` passed.

**How.** The bats image ships both libraries, loaded by name with
`bats_load_library`; elsewhere vendor them and `load` them as in
[SH-038](SH-038--bats-load-in-setup.md) (the system-library form is
[SH-028](../portability/SH-028--bats-load-library.md)).

```bash
setup() {
  bats_load_library bats-support
  bats_load_library bats-assert
}

@test "greet fails with its message" {
  run greet
  assert_failure 3
  assert_output "actual"
}
```

Leaving bats-support out breaks bats-assert's failure path rather than
degrading it: with only bats-assert loaded, a passing `assert_output` worked,
but a failing one died with `batslib_decorate: command not found` (status 127).
Load bats-support wherever you load bats-assert.

**When NOT to apply.** A check no helper expresses, such as a numeric
comparison of `$output` or a file test, may use `[ ]` or `[[ ]]`; put the
value in a message on failure yourself (`echo "output: $output" >&2`) or use
`assert_equal`. A repository that cannot vendor or install bats-assert (a
locked-down CI image) can keep raw checks, but should print `$output` before
each one so a failure is readable.
