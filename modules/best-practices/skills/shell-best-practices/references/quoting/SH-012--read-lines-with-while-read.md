---
type: Best-Practice Rule
title: "Read command output line by line with `while IFS= read -r`, not `for x in $(...)`"
description: "Iterate over command output with `while IFS= read -r line` and over files with a glob; `for x in $(cmd)` or `$(ls)` splits on whitespace and globs each word (SC2013, SC2045)."
tags: [quoting, portability]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:44.456641Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:44.456641Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck-wiki master (b71ce56d22d0); bash 5.3; bash 3.2; bash 4.0; dash (debian:stable-slim)"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-sc2045", resource: "https://www.shellcheck.net/wiki/SC2045"}
---

**What.** Loop over lines of command output with `while IFS= read -r line; do …; done < <(cmd)` (bash; in POSIX `sh` redirect from a file or here-document instead). Loop over files with a glob, `for f in dir/*`. Never write `for x in $(cmd)` or `for f in $(ls)`. `mapfile -t` is a shorter bash-4+ alternative, but macOS's `/bin/bash` 3.2 lacks it.

**Why.** `for` over `$(…)` splits on whitespace, not lines, and glob-expands every word.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md
> Note: Be cautious using a for-loop to iterate over output, as in `for var in $(...)`, as the output is split by whitespace, not by line.

Source: https://www.shellcheck.net/wiki/SC2045
> When looping over a set of files, it's always better to use globs when possible. Using command expansion causes word splitting and glob expansion, which will cause problems for certain filenames

Observed on bash 5.3 and 3.2 with a file holding the lines `a b` and `  c`: `for x in $(cat f)` yielded `<a> <b> <c>`; `while IFS= read -r l` yielded `<a b> <  c>`. Without `IFS=`, `read` strips leading whitespace (`<a b> <c>`). With files `g/a b` and `g/c`, `for f in $(ls g)` yielded `<a> <b> <c>` while `for f in g/*` yielded `<g/a b> <g/c>`. `mapfile -t m < f` worked on bash 5.3 (rc=0) and failed on 3.2 (`mapfile: command not found`, rc=127). ShellCheck 0.12.0 reports `SC2013` (info) for `for y in $(cat f)` and `SC2045` (error) for `for z in $(ls)`.

**How.**

```bash
while IFS= read -r line; do
  printf '%s\n' "$line"
done < <(git ls-files '*.sh')

for f in logs/*.log; do
  [[ -e $f ]] || break    # glob matched nothing
  gzip -- "$f"
done
```

Prefer `< <(cmd)` to `cmd | while …` when the loop sets variables you need afterwards: the pipe runs the loop in a subshell (see [SH-015](../safety/SH-015--no-pipe-into-while-loop.md)).

**When NOT to apply.** A `for` over `$(…)` is fine when the output is a short list of tokens you control that cannot contain whitespace or glob characters (for example `for n in $(seq 1 5)`), ideally with a comment. In POSIX `sh`, `< <(cmd)` fails (dash: `Syntax error: redirection unexpected`): write to a temporary file and redirect from it, or pipe into the loop when the subshell does not matter. For bash 4+ only, `mapfile -t arr < <(cmd)` replaces the loop when you want an array.
