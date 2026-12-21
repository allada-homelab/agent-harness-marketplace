---
type: Best-Practice Rule
title: Use `declare -g` for globals in `load`ed or function-sourced helpers
description: In a helper that bats `load`s, or any file sourced from inside a function, set globals with `declare -g NAME=...` (bash 4.2+) or a plain assignment, never a bare `declare`.
tags: [bats, testing]
x-bp-when: bats
x-bp-requires: bash>=4.2
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:12.092684Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:12.092684Z", x-bp-against: "bats-core v1.14.0 (eb7f42f8d608); bash 3.2; bash 4.1; bash 4.2; bash 5.3"}
sources:
  - {id: "bats-gotchas", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/gotchas.rst"}
---

**What.** In a helper file that bats `load`s, or any file sourced from inside
a function, define each global with `declare -g NAME=value`, or with a plain
`NAME=value` assignment. Never use a bare `declare NAME=value` for a variable
the tests read.

**Why.** `load` sources the helper from inside the `load` function, and
`declare` creates a function-local variable, so the variable disappears when
`load` returns and the test sees it empty, with no error.
Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/gotchas.rst

> `load` sources the helper file from inside the `load` shell function. Bash's
> `declare` builtin creates function-local variables by default, so any
> variable set with a bare `declare` in the loaded file goes out of scope as
> soon as `load` returns and is not visible to your tests.

**How.** Observed on bats 1.14.0, with `load helpers` in `setup`:
`declare MY_VAR=v` left `MY_VAR` empty in the test (it failed), while
`declare -g MY_G=g` and a plain `MY_PLAIN=p` were both visible.

```bash
# helpers.bash, loaded with: load helpers
declare -g MY_G="some value"   # bash 4.2+
MY_PLAIN="some value"          # any bash; global through dynamic scope
```

`declare -g` needs bash 4.2: bash 3.2 and 4.1 (macOS `/bin/bash` is 3.2)
print `declare: -g: invalid option` and leave the variable unset, while 4.2
and 5.3 set it. A plain assignment worked in function scope on 3.2, 4.1, 4.2
and 5.3.

**When NOT to apply.** A variable meant to be local to the helper's own
function keeps `local` or a bare `declare`. When the helper must also run on
bash older than 4.2, use the plain assignment instead of `declare -g`.
