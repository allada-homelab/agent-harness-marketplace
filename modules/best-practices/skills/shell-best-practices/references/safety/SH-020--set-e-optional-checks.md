---
type: Best-Practice Rule
title: Scripts that rely on set -e enable ShellCheck's check-set-e-suppressed and check-extra-masked-returns
description: "In a repository whose scripts rely on `set -e`, enable `check-set-e-suppressed` and `check-extra-masked-returns` in `.shellcheckrc` and fix flagged calls by invoking the function on its own line."
tags: [shellcheck, errexit]
x-bp-when: set-e
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:04.051938Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:04.051938Z", x-bp-against: "ShellCheck wiki master (b71ce56d22d0); ShellCheck 0.12.0 (5e068a5700cf)"}
sources:
  - {id: "shellcheck-optional", resource: "https://www.shellcheck.net/wiki/Optional"}
  - {id: "shellcheck-changelog", resource: "https://github.com/koalaman/shellcheck/blob/5e068a5700cfc7e21db525029ec393626d36fbd4/CHANGELOG.md"}
---

**What.** A repository whose scripts rely on `set -e` adds `enable=check-set-e-suppressed` (SC2310, SC2311) and `enable=check-extra-masked-returns` (SC2312) to its `.shellcheckrc` ([SH-032](../tooling/SH-032--root-shellcheckrc.md)). Fix each flagged site by calling the function on its own line, or by assigning the substitution to a variable first.

**Why.** `set -e` is silently off inside a function called from `if`, `&&`, `||`, `!` or `$( )`, and a command substitution used as an argument hides its status. Neither is reported by default. Checked on ShellCheck v0.12.0 against a `set -e` script: without the options none of SC2310, SC2311 or SC2312 was reported; with them, `if cleanup`, `cleanup && ...` gave `SC2310`, `x=$(cleanup)` gave `SC2311`, and `rm -r "$(pwd)/home"` gave `SC2312`, all at info (note) severity.

Source: https://www.shellcheck.net/wiki/Optional

> ShellCheck supports additional checks that are not enabled by default. These are generally subjective or stylistic.

> name:    check-set-e-suppressed
> id:      SC2310, SC2311
> desc:    Notify when set -e is suppressed during function invocation

Source: https://github.com/koalaman/shellcheck/blob/5e068a5700cfc7e21db525029ec393626d36fbd4/CHANGELOG.md

> SC2312: `cmd || echo ..` is now considered handling failure

**How.**

```ini
# .shellcheckrc
enable=check-set-e-suppressed
enable=check-extra-masked-returns
```

```bash
set -e
cleanup            # on its own line: a failure now exits
v="$(date)"        # assigned first, so its status counts
rm -r "${v:?}/home"
```

The fixed script produced no SC2310, SC2311 or SC2312. Since v0.12.0, `y=$(f || echo fallback)` no longer triggers SC2312 (checked: no output), so a handled failure needs no further change. Both checks are info severity: they appear only when the gate's severity threshold is `info` ([SH-031](../tooling/SH-031--shellcheck-in-ci.md)).

**When NOT to apply.** Scripts that check every status explicitly and do not rely on `set -e`, and repositories that do not run ShellCheck. The wiki calls optional checks subjective, so enable these two by name and not through `enable=all`.
