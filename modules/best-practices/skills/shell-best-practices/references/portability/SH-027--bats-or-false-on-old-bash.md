---
type: Best-Practice Rule
title: "In bats tests that may run on bash < 4.1 (macOS /bin/bash 3.2), end non-final `[[ ]]` / `(( ))` assertions with `|| false`"
description: In `.bats` files that may run on bash older than 4.1 (macOS `/bin/bash` 3.2), end every non-final `[[ ... ]]` or `(( ... ))` assertion with `|| false` so a failure fails the test.
tags: [bats, portability, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:41.793263Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:41.793263Z", x-bp-against: "bats v1.14.0 (eb7f42f8d608); bash 3.2; bash 4.0; bash 4.1; bash 5.3"}
sources:
  - {id: "bats-gotchas", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/gotchas.rst"}
---

**What.** In `.bats` files that may run under bash older than 4.1, end every
`[[ ... ]]` or `(( ... ))` assertion that is not the last command of the test
with `|| false`.

**Why.** A bats test aborts on its first failing command, through `set -e`
semantics. On bash before 4.1 a failing `[[ ]]` or `(( ))` does not trip that
unless it is the last command, so the test continues and can pass with a
failed assertion. macOS ships bash 3.2 as `/bin/bash`, so a suite that passes
on a Linux CI runner can be silently weaker on a developer's Mac.
Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/gotchas.rst

> The `set -e` handling of `[[ ]]` and `(( ))` changed in Bash 4.1. Older versions, like 3.2 on MacOS,
> don't abort the test when they fail, unless they are the last command before the (test) function returns,
> making their exit code the return code.

**How.**

```bash
@test "reads the config" {
  run mytool --show
  [[ $output == *"ready"* ]] || false   # not the last command: needs || false
  (( status == 0 )) || false
  [[ -f out.txt ]]                      # last command: its exit code is the test result
}
```

`[ ]` is not affected, but cannot replace every `[[ ]]` use. Observed in the
official `bash` images: inside a function under `set -e`, `[[ a == b ]]` and
`(( 0 ))` followed by `echo` printed and exited 0 on bash 3.2 and 4.0, and
exited 1 without printing on 4.1 and 5.3. With `|| false` the function exited
1 on 3.2, 4.0, 4.1 and 5.3. The same gap affects any bash 3.2 script that relies
on `set -e`, not only bats tests.

**When NOT to apply.** A suite that only ever runs on bash 4.1 or newer (Linux
CI plus Homebrew bash on the Macs) does not need it; the repo can enforce that
floor with `bats_require_minimum_version` and a documented bash requirement.
The last command of a test never needs `|| false`.
