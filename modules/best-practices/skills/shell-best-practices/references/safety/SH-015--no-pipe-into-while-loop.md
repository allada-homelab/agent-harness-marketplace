---
type: Best-Practice Rule
title: Do not pipe into a while loop that sets variables; use process substitution or readarray
description: "When a loop sets variables used after it, feed it with `done < <(cmd)` or collect with `readarray -t arr < <(cmd)` instead of `cmd | while ...`, which runs the loop in a subshell."
tags: [pipelines]
x-bp-when: bash
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:03.459102Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:03.459102Z", x-bp-against: "Google Shell Style Guide gh-pages (c0dac57f2c52); ShellCheck 0.12.0 (5e068a5700cf); bash 5.3; bash 4.0; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** If a `while` loop assigns variables (counters, flags, arrays) that the script reads after it, feed the loop from process substitution (`done < <(cmd)`) or collect the lines with `readarray -t arr < <(cmd)`. Do not write `cmd | while ...`.

**Why.** Each stage of a pipeline runs in a subshell, so assignments inside the loop vanish when it ends, with no error. Observed on bash 5.3: a counter incremented in `printf 'a\nb\n' | while ...` prints `0` afterwards, and `0` on 3.2 and 4.0 as well; the `done < <(...)` form prints `2` on all three. ShellCheck reports it as `SC2030` and `SC2031` at note (info) severity, so a gate set to `--severity=warning` does not see it ([SH-031](../tooling/SH-031--shellcheck-in-ci.md)).

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Use process substitution or the `readarray` builtin (bash4+) in preference to piping to `while`. Pipes create a subshell, so any variables modified within a pipeline do not propagate to the parent shell.

**How.**

```bash
n=0
while IFS= read -r line; do
  n=$(( n + 1 ))
done < <(your_command)
echo "${n}"

readarray -t lines < <(your_command)   # bash 4.0+
```

`done < <(...)` works on bash 3.2. `readarray` does not exist there: observed `readarray: command not found` on bash 3.2 and a working array on 4.0 and 5.3 (macOS `/bin/bash` is 3.2). Use `while ... done < <(...)` where macOS support matters. For the read loop itself see [SH-012](../quoting/SH-012--read-lines-with-while-read.md).

**When NOT to apply.** A loop that only produces output (prints, writes files, calls commands) and sets nothing the script reads afterwards. A script that sets `shopt -s lastpipe` with job control off (the default in scripts) runs the last pipeline stage in the current shell: observed `2` on bash 5.3, while 3.2 and 4.0 reject the option (`invalid shell option name`). `<(...)` is not POSIX `sh`; a `sh` script writes the output to a temporary file instead. Process substitution also hides the producer's exit status from `set -e`, so check it if the producer's failure matters.
