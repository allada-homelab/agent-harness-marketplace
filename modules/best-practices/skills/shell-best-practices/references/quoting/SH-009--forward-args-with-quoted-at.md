---
type: Best-Practice Rule
title: Pass arguments on with "$@", never $* or unquoted $@
description: "Forward a script's or function's arguments with `\"$@\"`; unquoted `$@` and `$*` re-split and glob them (SC2068, SC2048), and quoted `\"$*\"` is only for building one message string."
tags: [quoting, functions]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:44.140704Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:44.140704Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck-wiki master (b71ce56d22d0); bash 5.3; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-sc2068", resource: "https://www.shellcheck.net/wiki/SC2068"}
---

**What.** Forward arguments with `"$@"`, which expands to the original arguments one for one, empty ones included. Never pass them on as unquoted `$@` or `$*`. Use quoted `"$*"` only when you want a single string, such as a log message.

**Why.** Unquoted `$@` and `$*` are split and globbed like any other unquoted expansion, so a wrapper corrupts filenames with spaces and silently drops empty arguments. Quoted `"$*"` does not split: it joins all arguments into one word.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md
> Use `"$@"` unless you have a specific reason to use `$*`, such as simply appending the arguments to a string in a message or log.

Source: https://www.shellcheck.net/wiki/SC2068
> `$@` will expand into multiple other arguments: `baz`, `foo`, `bar`, `file.txt`, `otherfile.jpg`, and (eventually) a list of most files on the system

Observed on bash 5.3 and 3.2 with `set -- 'a b' ''`: `$@` and `$*` both gave `<a> <b>` (re-split, empty argument gone), `"$*"` gave one word `<a b >`, and `"$@"` gave `<a b> <>`. A wrapper `g $@` called with `'my file' ''` passed `<my> <file>`; `g "$@"` passed `<my file> <>`. ShellCheck 0.12.0 reports unquoted `$@` as `SC2068` (error) and `$*` as `SC2048` (warning); quoted `"$*"` is not flagged.

**How.**

```bash
run() {
  log "running: $*"        # one string for a message
  command "$@"             # arguments forwarded intact
}
run cp 'my file' /tmp
```

The same applies to arrays: `"${arr[@]}"`, not `${arr[@]}` or `${arr[*]}` (see [SH-011](SH-011--arrays-for-argument-lists.md)).

**When NOT to apply.** `"$*"` is correct when you need all arguments as one word, for example in a log line or with a chosen separator via `IFS`. Unquoted `$@` is right only when you want each argument globbed or split again, which is rare enough to deserve a comment.
