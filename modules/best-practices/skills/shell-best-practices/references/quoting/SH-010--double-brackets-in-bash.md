---
type: Best-Practice Rule
title: "In bash scripts use `[[ … ]]` for tests, not `[ … ]` or `test`"
description: "Write tests in bash scripts as `[[ … ]]` (no word splitting or globbing inside) and enable ShellCheck's opt-in `require-double-brackets` (SC2292), since the default run never flags `[ ]`."
tags: [quoting, shellcheck]
x-bp-when: bash
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:44.240866Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:44.240866Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck-wiki master (b71ce56d22d0); bash 5.3; bash 3.2; dash (debian:stable-slim)"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-sc2292", resource: "https://www.shellcheck.net/wiki/SC2292"}
---

**What.** Bash scripts write conditions as `[[ … ]]`, never `[ … ]` or `test`. Add `enable=require-double-brackets` to `.shellcheckrc` so ShellCheck enforces it. Quote the right-hand side of `==` and `!=` when it must match literally. POSIX `sh` scripts keep `[ ]` with quoted operands.

**Why.** Inside `[[ ]]` there is no word splitting or pathname expansion, so an empty or spaced variable cannot break the test.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md
> `[[ … ]]` reduces errors as no pathname expansion or word splitting takes place between `[[` and `]]`.

Observed on bash 5.3 and 3.2 with `f='a b'`: `[ $f = "a b" ]` failed with `[: too many arguments` (rc=2) and, with `e=''`, `[ $e = x ]` failed with `unary operator expected` (rc=2); the `[[ $f == "a b" ]]` form worked in both cases. The right-hand side of `==` is a pattern unless quoted: with `pat='a*'`, `[[ $f == $pat ]]` matched and `[[ $f == "$pat" ]]` did not.

ShellCheck does not enforce the preference by default. ShellCheck 0.12.0 printed nothing for `[ -e /etc/issue ]` in a bash script; with `--enable=require-double-brackets` it printed `SC2292 (style): Prefer [[ ]] over [ ] for tests in Bash/Ksh/Busybox.` The same flag stays silent for a `#!/bin/sh` script.

Source: https://www.shellcheck.net/wiki/SC2292
> This is an [[optional]] rule, which means that it has a special "long name" and is not enabled by default.

An unquoted pattern on the right-hand side is flagged by default as `SC2053` (warning).

**How.**

```bash
# .shellcheckrc
enable=require-double-brackets
```

```bash
if [[ -n $name && -e $dir/$name ]]; then …; fi
if [[ $answer == "y" ]]; then …; fi      # literal match
if [[ $file == *.tar.gz ]]; then …; fi   # intended pattern, unquoted
```

**When NOT to apply.** Scripts that must run under `sh`, dash or busybox ash use `[ ]` (see [SH-024](../portability/SH-024--declare-shell-dialect.md)); `[[` fails there (dash: `[[: not found`, rc=127). Inside `[[ ]]` an unquoted right-hand side is a pattern, so quote it whenever you mean a literal string.
