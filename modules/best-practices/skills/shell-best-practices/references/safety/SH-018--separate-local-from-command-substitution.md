---
type: Best-Practice Rule
title: "Separate `local`/`export`/`declare`/`readonly` from an assignment that uses a command substitution"
description: "Write `local x; x=\"$(cmd)\"` and not `local x=\"$(cmd)\"`, and likewise for `export`, `declare` and `readonly`, so the command's exit status is not replaced by the builtin's 0."
tags: [functions, errexit]
x-bp-when: bash
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:03.822743Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:03.822743Z", x-bp-against: "Google Shell Style Guide gh-pages (c0dac57f2c52); ShellCheck wiki master (b71ce56d22d0); ShellCheck 0.12.0 (5e068a5700cf); bash 5.3; bash 4.0; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-sc2155", resource: "https://www.shellcheck.net/wiki/SC2155"}
---

**What.** When the value comes from a command substitution, declare on one line and assign on the next: `local x` then `x="$(cmd)"`. The same applies to `export`, `declare` and `readonly`.

**Why.** In `local x="$(cmd)"` the exit status is that of `local`, which is 0, so `set -e`, `|| return`, `if ! ...` and `$?` all miss `cmd`'s failure. Observed on bash 5.3 (bash 3.2 and 4.0 behave the same): `local x="$(false)"`, `export A="$(false)"`, `declare B="$(false)"` and `readonly C="$(false)"` each left `$?` at 0, while `local y; y="$(false)"` left it at 1, and under `set -e` the split form exited and the combined form kept running.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Declaration and assignment must be separate statements when the assignment value is provided by a command substitution; as the `local` builtin does not propagate the exit code from the command substitution.

Source: https://www.shellcheck.net/wiki/SC2155

> In the original code, the return value of `mycmd` is ignored, and `export` will instead always return true. This may prevent conditionals, `set -e` and traps from working correctly.

**How.**

```bash
fetch() {
  local body
  body="$(curl -fsS "$1")" || return
  export LAST_BODY
  LAST_BODY="${body}"
}
```

ShellCheck `SC2155` flags all four builtins by default (checked on v0.12.0: `local`, `export`, `readonly` and `declare` each gave SC2155 at warning severity). It does not flag `local -r x=$(cmd)`; the `check-extra-masked-returns` optional check does ([SH-020](SH-020--set-e-optional-checks.md)). `declare`/`local` are bash and ksh builtins ([SH-017](SH-017--local-function-variables.md)).

**When NOT to apply.** When the failure is meant to be ignored (`local x="$(cmd)"` where an empty value is fine); then say so with `|| true` on a separate assignment so the intent is visible. Assigning a literal or a plain expansion has no status to lose.
