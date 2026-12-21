---
type: Best-Practice Rule
title: "Do arithmetic with `$(( ))` (and `(( ))` only as a condition) and simple string edits with parameter expansion, never `expr`, `$[ ]`, `let` or `echo | sed`"
description: Use `$(( ))` for arithmetic, `(( ))` only as a condition, and `${v#p}` / `${v%p}` for simple string edits; never `expr`, `$[ ]`, `let` or `$(echo "$v" | sed ...)`.
tags: [portability, shellcheck]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:28:23.008929Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:41.584227Z", x-bp-against: "shellcheck v0.12.0 (5e068a5700cf); google-shellguide gh-pages (c0dac57f2c52); bash 5.3; bash 3.2; dash (debian:stable-slim)"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:28:23.008929Z", x-bp-against: "dash (debian:stable-slim)"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** Arithmetic uses `$(( ))`: assign with `i=$(( i + 1 ))`. In bash, use
`(( ))` only as a condition (`if (( n > 3 ))`, `while (( i < n ))`). Simple
prefix, suffix and substitution edits use `${v#p}` and `${v%p}` (POSIX) or
`${v/p/r}` (bash only). Do not use `expr`, `$[ ]`, `let`, or
`$(echo "$v" | sed ...)` for these.

**Why.** `$[ ]` is deprecated bash-only syntax; `dash` prints it literally.
Each `expr` or `$(echo | sed)` forks a process, and `echo` can mangle a value:
in `dash`, `echo "$v"` treated `v=-n` as an option and expanded a `\n` inside
the value. A standalone `(( ))` that evaluates to
0 has exit status 1 and aborts a script running under `set -e`; see
[SH-016](../safety/SH-016--set-e-arithmetic-commands.md). Assigning with
`$(( ))` has no such trap.
Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Never use the `$[ … ]` syntax, the `expr` command, or the `let` built-in.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> We prefer the use of builtins such as the
> [*Parameter Expansion*](https://www.gnu.org/software/bash/manual/html_node/Shell-Parameter-Expansion.html)
> functionality provided by `bash` as it's more efficient, robust, and portable
> (especially when compared to things like `sed`).

**How.**

```sh
i=$(( i + 1 ))             # not: i=$(expr "$i" + 1), i=$[i+1], let i++
file=${path##*/}           # POSIX: strip the longest "*/" prefix
name=${file%.*}            # POSIX: strip the shortest ".*" suffix
new=${s/#foo/bar}          # bash only, not dash
if (( n > 3 )); then ...   # bash: (( )) as a condition only
```

Observed: `dash` printed `$[1+2]` literally and `3` for `$((1+2))`, and
rejected `${x/#foo/bar}` with "Bad substitution"; bash 3.2 and 5.3 evaluated
all three, and bash 5.3 exits 1 on a standalone `(( 0 ))` under `set -e`.
ShellCheck v0.12.0 reports `$[ ]` as `SC2007` (and `SC3007` in `sh` scripts),
`expr` as `SC2003`, and `let` in `sh` as `SC3039`. The `SC2003` message also
suggests `[[ ]]`, which is bash only: in an `sh` script follow this rule, not
that hint.

**When NOT to apply.** `expr` is the only tool for a regex match or a length
on a truly ancient POSIX shell without `$(( ))`; any modern `sh` has it. A
substitution with a regex or many edits (`sed -E`, multiple `s///`) is clearer
and no less correct as a `sed` call than as nested expansions; do not chain
parameter expansions to avoid one `sed`.
