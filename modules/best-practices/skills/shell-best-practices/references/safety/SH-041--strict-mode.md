---
type: Best-Practice Rule
title: Start every script with `set -euo pipefail` and handle the places where `-e` does not fire
description: "Put `set -euo pipefail` right after the shebang of every executable script, and handle the contexts where `-e` is ignored, unset-array expansion on bash before 4.4, and command substitutions that do not inherit `-e` in bash."
tags: [errexit, pipelines]
generated: {by: "agent:claude-code", at: "2026-12-21T10:49:28.234628Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T10:49:28.234628Z", x-bp-against: "bash manual 5.3; bash 3.2, 4.0, 4.3, 4.4, 5.3; dash 0.5.12 (debian:stable-slim)"}
sources:
  - {id: "bash-manual", resource: "https://git.savannah.gnu.org/cgit/bash.git/tree/doc/bashref.texi?h=bash-5.3"}
---

**What.** An executable script turns on all three options as its first
command: `-e` (exit when a command fails), `-u` (an unset variable is an
error) and `-o pipefail` (a pipeline fails when any stage fails). It then
writes failure-tolerant commands explicitly (`|| true`, `if ! cmd`) rather
than relying on the defaults to ignore them.

**Why.** Without these options a script keeps going after a failed `cd`,
expands a misspelled variable to an empty string, and reports success for
`curl … | tar x` when `curl` failed. The bash manual defines the pipeline
case:

Source: https://git.savannah.gnu.org/cgit/bash.git/tree/doc/bashref.texi?h=bash-5.3

> If set, the return value of a pipeline is the value of the last
> (rightmost) command to exit with a non-zero status, or zero if all
> commands in the pipeline exit successfully.
> This option is disabled by default.

Observed on bash 3.2, 4.0, 4.3, 4.4 and 5.3, and on dash 0.5.12
(debian:stable-slim): under `set -e`, `false | true; echo survived` printed
`survived` and exited 0. With `set -eo pipefail` it printed nothing and
exited 1. Under `set -u`, `echo "$nope"` exited with `nope: unbound
variable` (dash: `parameter not set`).

`-e` does not make failures impossible to miss, and the manual lists where it
is ignored:

Source: https://git.savannah.gnu.org/cgit/bash.git/tree/doc/bashref.texi?h=bash-5.3

> The shell does not exit if the command that fails is part of the
> command list immediately following a
> `while` or `until` reserved word,
> part of the test in an `if` statement,
> part of any command executed in a `&&` or `||` list except
> the command following the final `&&` or `||`,

This reaches into functions. With `f() { false; echo still-ran; }`,
`if f; then …` printed `still-ran` on every version above. Three more cases
to know:

- **Command substitutions do not inherit `-e` in bash.** `x=$(false; echo
  after)` set `x=after` on bash 3.2–5.3, but dash exited. Bash 4.4 and later
  have `shopt -s inherit_errexit`, after which bash 4.4 and 5.3 exited too.
  On bash 4.3 that `shopt` line fails, and under `set -e` it ends the script.
- **`"${a[@]}"` with an empty array is an error under `-u` before bash
  4.4.** On bash 3.2, 4.0 and 4.3, `set -u; a=(); printf '[%s]'
  "${a[@]}"` failed with `a[@]: unbound variable`. On 4.4 and 5.3 it
  succeeded. `${a[@]+"${a[@]}"}` worked on all five.
- **A declaration hides its command's status.** `local x=$(false)` keeps
  running; see [SH-018](SH-018--separate-local-from-command-substitution.md).
  Arithmetic commands and ShellCheck's opt-in `set -e` checks are in
  [SH-016](SH-016--set-e-arithmetic-commands.md) and
  [SH-020](SH-020--set-e-optional-checks.md).

**How.**

```bash
#!/usr/bin/env bash
set -euo pipefail
shopt -s inherit_errexit 2>/dev/null || true  # bash 4.4+; older bash lacks it

name=${1:-}                    # an optional argument, safe under -u
grep -q pattern file || true   # no match is an expected result here
if ! out=$(fetch); then        # a handled failure
  echo "fetch failed" >&2
  exit 1
fi
```

**When NOT to apply.**
- **A sourced library.** It runs in the caller's shell, so `set` there
  changes the caller's options (observed: a caller sourcing a library that
  runs `set -e` had `e` in `$-` afterwards). Leave the options to the
  executable that sources it.
- **A script that must keep going after failures** (a cleanup or
  best-effort status report). It may leave `-e` off, but it then checks
  every command that matters, and it keeps `-u` and `pipefail`.
