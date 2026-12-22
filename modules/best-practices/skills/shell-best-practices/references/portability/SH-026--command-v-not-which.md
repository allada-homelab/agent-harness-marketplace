---
type: Best-Practice Rule
title: "Use `command -v`, not `which`, to test for or locate a command; enable ShellCheck's `deprecate-which`"
description: Test for or resolve a command with `command -v name`, never `which`; set `enable=deprecate-which` in `.shellcheckrc` so SC2230 flags `which`, which ShellCheck leaves off by default.
tags: [portability, shellcheck]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:28:23.118378Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:41.690356Z", x-bp-against: "shellcheck v0.12.0 (5e068a5700cf); shellcheck-wiki master (b71ce56d22d0); dash (debian:stable-slim)"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:28:23.118378Z", x-bp-against: "debianutils which (debian:stable-slim); BusyBox which (bash:5.3 image)"}
sources:
  - {id: "shellcheck-optional", resource: "https://www.shellcheck.net/wiki/Optional"}
  - {id: "shellcheck-changelog", resource: "https://github.com/koalaman/shellcheck/blob/5e068a5700cfc7e21db525029ec393626d36fbd4/CHANGELOG.md"}
---

**What.** Test for or resolve a command with `command -v name`, for example
`if command -v jq >/dev/null 2>&1; then`. Do not call `which`. Put
`enable=deprecate-which` in `.shellcheckrc` so ShellCheck enforces it.

**Why.** `command -v` is a POSIX shell builtin that also finds functions
and builtins; `which` is a separate, non-standard program that may be
missing from minimal images and sees only files on `PATH`: on Debian,
`which cd` printed nothing and exited 1 where `command -v cd` printed `cd`.
Its options differ by implementation, too: BusyBox `which` rejects `-v`.
ShellCheck's `SC2230` check is off by default, so without the opt-in `which`
passes lint unnoticed.
Source: https://www.shellcheck.net/wiki/Optional

> name:    deprecate-which
> id:      SC2230
> wiki:    https://www.shellcheck.net/wiki/SC2230
> desc:    Suggest 'command -v' instead of 'which'

Source: https://github.com/koalaman/shellcheck/blob/5e068a5700cfc7e21db525029ec393626d36fbd4/CHANGELOG.md

> SC2230: 'command -v' suggestion is now off by default (-i deprecate-which)

**How.**

```sh
if ! command -v jq >/dev/null 2>&1; then
  echo "jq is required" >&2
  exit 1
fi
```

```
# .shellcheckrc
enable=deprecate-which
```

Observed on ShellCheck v0.12.0: a script using `which jq` is clean by
default (rc=0); with `-o deprecate-which`, or `enable=deprecate-which` in
`.shellcheckrc`, it reports `SC2230 (info): 'which' is non-standard. Use
builtin 'command -v' instead.` (rc=1). In `dash`, `command -v` printed the path
for `ls`, the bare name for the builtin `cd` and for a function, and exited
127 for a missing command.

**When NOT to apply.** When the script needs the path of an executable on disk
and nothing else, `command -v` still works but returns a function or builtin
name if one shadows it; use `type -P name` (bash) for the file only. `which`
inside a one-off interactive command line is harmless; the rule is about
scripts.
