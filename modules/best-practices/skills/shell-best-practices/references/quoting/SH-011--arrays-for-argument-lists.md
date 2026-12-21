---
type: Best-Practice Rule
title: Build argument lists in bash arrays expanded as "${arr[@]}", not in strings
description: "Collect a dynamic argument list in a bash array and pass `\"${arr[@]}\"`, never a flags string or `eval`; fill arrays with `while IFS= read -r`, not `arr=($(cmd))` (SC2207, SC2206)."
tags: [arrays, quoting]
x-bp-when: bash
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:44.343621Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:44.343621Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck-wiki master (b71ce56d22d0); bash 5.3; bash 3.2; bash 4.0"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-sc2207", resource: "https://www.shellcheck.net/wiki/SC2207"}
---

**What.** Store a dynamic list of arguments in an array (`args=(--foo --greeting="Hello world")`) and pass it as `"${args[@]}"`. Do not keep it in a string that is later expanded unquoted or passed through `eval`. Fill an array from command output with a `while IFS= read -r` loop (or `mapfile -t` on bash 4+), not `arr=($(cmd))`. In POSIX `sh`, which has no arrays, build the list in the positional parameters with `set --`.

**Why.** A string cannot carry an argument that contains a space: the quotes inside it are data, not syntax. That pushes authors toward `eval` (see [SH-030](../security/SH-030--avoid-eval.md)).

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md
> Using a single string for multiple command arguments should be avoided, as it inevitably leads to authors using `eval` or trying to nest quotes inside the string, which does not give reliable or readable results and leads to needless complexity.

Observed on bash 5.3 and 3.2 with `flags='--foo --greeting="Hello world"'`: `p $flags` received `<--foo> <--greeting="Hello> <world">`; the array `args=(--foo --greeting="Hello world")` passed as `"${args[@]}"` gave `<--foo> <--greeting=Hello world>`, identical on both versions. ShellCheck 0.12.0 flags `a=($(ls))` as `SC2207` (warning) and `b=($x)` as `SC2206` (warning). Both messages suggest `mapfile`, which does not exist on macOS's bash 3.2 (observed: `mapfile: command not found`, rc=127), so the portable fix is the read loop that the ShellCheck wiki lists for "bash 3.x+".

Source: https://www.shellcheck.net/wiki/SC2207
> ```
> # For bash 3.x+, must not be in posix mode, may use temporary files
> array=()
> while IFS='' read -r line; do array+=("$line"); done < <(mycommand)
> ```

**How.**

```bash
args=(--foo --bar='baz')
args+=(--greeting="Hello ${name}")
mybinary "${args[@]}"

files=()
while IFS= read -r line; do files+=("$line"); done < <(find . -name '*.log')
```

POSIX `sh` equivalent: `set -- --foo; set -- "$@" --greeting="Hello world"; mybinary "$@"` (observed to give `<--foo> <--greeting=Hello world>` on bash).

**When NOT to apply.** Arrays are a bash feature: a script that declares `#!/bin/sh` uses `set --` instead. Do not use arrays as general data structures; if you need that, the script is a candidate for another language. A string holding one word list you control, expanded unquoted on purpose with a comment, is the exception noted in [SH-008](SH-008--quote-expansions.md).
