---
type: Best-Practice Rule
title: Avoid eval; build commands with arrays and assign with printf -v after validating the name
description: Do not use `eval`; build dynamic argument lists in arrays, assign computed variable names with `printf -v` only after checking the name is a plain identifier, and dispatch with `case`.
tags: [security, arrays]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:28:23.008929Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:19:31.015814Z", x-bp-against: "google/styleguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck.wiki master (b71ce56d22d0); bash 5.3.20; bash 3.2.57; bash 5.2.37 debian:stable-slim"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:19:39.758647Z", x-bp-against: "google/styleguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck.wiki master (b71ce56d22d0); bash 5.3.20; bash 3.2.57; bash 5.2.37 debian:stable-slim"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:28:23.008929Z", x-bp-against: "dash (debian:stable-slim)"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** Do not call `eval`. Build a dynamic command as an array and run `"${cmd[@]}"` (see [SH-011](../quoting/SH-011--arrays-for-argument-lists.md)). Assign to a computed variable name with `printf -v "$name" '%s' "$value"`, after checking that `$name` matches `[A-Za-z_][A-Za-z0-9_]*`. Choose between commands with `case`. `eval` stays acceptable on a constant string or on the output of a trusted tool built for it (`eval "$(ssh-agent -s)"`), with a comment saying why.

**Why.** `eval` parses its arguments as shell code a second time, so a file name, command output or user input that reaches it can run commands, and the variables it sets cannot be inspected beforehand.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Eval munges the input when used for assignment to variables and can set variables without making it possible to check what those variables were.

Observed on bash 5.3 and 3.2: with a file named `x; echo INJECTED #`, `eval "ls -- $f"` printed `INJECTED`, while `cmd=(ls -- "$f"); "${cmd[@]}"` listed the file. `eval "n=$v"` with `v='a b'` failed with `b: command not found`. ShellCheck v0.12.0 reports `eval "$@"` and `eval "${cmd[@]}"` as `SC2294`, and `eval $(set_my_variables)` as `SC2046`, but nothing flags `eval` as such, so a reviewer should grep for it.

`printf -v` and `declare` avoid `eval`, but an unvalidated name is still code. On bash 5.3 and 3.2, `declare "arr[\$(echo PWNED)]=1"` ran the command substitution; `printf -v 'arr[$(echo PWNED)]' %s 1` ran it on bash 5.3 and was rejected as `not a valid identifier` on 3.2. Do not rely on the older behavior.

**How.**

```bash
# Arguments: an array, never an eval'd string
cmd=(rsync -a)
[[ -n ${exclude-} ]] && cmd+=(--exclude "$exclude")
"${cmd[@]}" -- "$src" "$dst"

# Computed variable name: validate first
set_var() {
  local name=$1 value=$2
  case $name in
    ([!A-Za-z_]* | *[!A-Za-z0-9_]*) printf 'bad name: %s\n' "$name" >&2; return 1 ;;
  esac
  printf -v "$name" '%s' "$value"
}

# Dispatch: case, not eval "do_$action"
case $action in
  start) do_start ;;
  stop)  do_stop ;;
  *)     printf 'unknown action: %s\n' "$action" >&2; exit 2 ;;
esac
```

`printf -v` needs bash 3.1 or later. Both snippets ran as written on bash 5.3 and 3.2 (the `case` pattern with a leading `(` and `[!...]` ranges are portable).

**When NOT to apply.** `eval` on a constant string, or on the output of a tool whose job is to emit shell assignments for `eval` (`ssh-agent -s`), because the text is not attacker-influenced. Leave a comment saying so. A script that must run under plain POSIX `sh` has no arrays and no `printf -v`; there, keep any unavoidable `eval` to one small helper function whose arguments are constants or have been checked against an allow-list (`dash` rejected both `a=(1)` and `printf -v`).
