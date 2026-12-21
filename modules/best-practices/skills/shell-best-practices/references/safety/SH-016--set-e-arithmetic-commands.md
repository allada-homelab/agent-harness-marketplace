---
type: Best-Practice Rule
title: "Under set -e, do not use a standalone `(( ))` whose value can be zero"
description: "In scripts with `set -e`, increment with `i=$(( i + 1 ))` and use `(( ... ))` only as a condition, because a standalone `(( i++ ))` evaluating to 0 exits on bash 4.1+."
tags: [errexit, arithmetic]
x-bp-when: set-e
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:03.594001Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:03.594001Z", x-bp-against: "Google Shell Style Guide gh-pages (c0dac57f2c52); bash 5.3; bash 5.0; bash 4.4; bash 4.2; bash 4.1; bash 4.0; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** In a script that relies on `set -e`, do arithmetic with an assignment (`i=$(( i + 1 ))`) and use `(( ... ))` only where its status is tested: `if`, `while`, `&&`, `||`. Do not write `(( i++ ))` or `(( n += x ))` as a statement of its own.

**Why.** `(( expr ))` returns status 1 when `expr` is 0, and `set -e` treats that as a failure. `i=0; (( i++ ))` evaluates to the old value 0, so the script exits on the first iteration. The behavior depends on the bash version, so a script can pass on macOS and die on Linux. Observed with `bash -c 'set -e; i=0; (( i++ )); echo survived'`: bash 4.1, 4.2, 4.4, 5.0 and 5.3 print nothing and exit 1; bash 3.2 and 4.0 print `survived` and exit 0.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> It is recommended to avoid using `(( … ))` as a standalone statement, and otherwise be wary of its expression evaluating to zero - particularly with `set -e` enabled. For example, `set -e; i=0; (( i++ ))` will cause the shell to exit.

**How.**

```bash
set -e
i=$(( i + 1 ))        # an assignment always succeeds
if (( i > limit )); then
  err "over limit"
fi
```

Checked on bash 5.3: `i=$(( i + 1 ))`, `if (( i > 5 ))` and `(( n )) && echo x` with `n=0` all continue under `set -e`. The last works because a failing command in an `&&` list does not trigger errexit.

**When NOT to apply.** A script that does not use `set -e` can use `(( i++ ))`, though `i=$(( i + 1 ))` is still the portable spelling. A `(( ))` known to be nonzero (`(( x = 5 ))`) is safe, but is easy to break in a later edit. Appending `|| true` also works when the zero result really is expected. For the wider set of `set -e` traps see [SH-020](SH-020--set-e-optional-checks.md).
