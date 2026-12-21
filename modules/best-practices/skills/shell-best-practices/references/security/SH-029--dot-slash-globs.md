---
type: Best-Practice Rule
title: Expand filename globs as `./*` (or after `--`) so dash-leading names are not parsed as options
description: Write a glob that expands into command arguments (`rm`, `mv`, `cp`, `chmod`, `tar`) as `./*` or `./*.ext`, or put `--` before it, so a file named `-rf` is a path and not an option.
tags: [security, quoting]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:19:39.631656Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:19:30.906725Z", x-bp-against: "google/styleguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck.wiki master (b71ce56d22d0); bash 5.3.20; bash 3.2.57; bash 5.2.37 debian:stable-slim"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:19:39.631656Z", x-bp-against: "google/styleguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck.wiki master (b71ce56d22d0); bash 5.3.20; bash 3.2.57; bash 5.2.37 debian:stable-slim"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-sc2035", resource: "https://www.shellcheck.net/wiki/SC2035"}
---

**What.** When a glob expands into the arguments of another command, anchor it with `./` (`rm ./*`, `cat ./*.txt`) or put `--` before it (`rm -- *`). A bare `*` expands to names that the command cannot tell apart from options.

**Why.** File names may begin with `-`, and the shell passes names and options the same way. A file named `-r` or `-f` in a directory the script globs turns `rm -v *` into a recursive or forced delete, and a file named `-n.txt` breaks `cat *.txt`. Whoever can create a file in that directory (an upload, an unpacked archive, a build artifact) controls the command's options.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> As filenames can begin with a `-`, it's a lot safer to expand wildcards with `./*` instead of `*`.

Source: https://www.shellcheck.net/wiki/SC2035

> A file named `-f` (`touch -- -f`) will not be deleted by the problematic code. It will instead be interpreted as a command line option, and `rm` will even report success.

Observed on bash 5.3 and 3.2 (BusyBox `rm`) and bash 5.2 (GNU coreutils) in a directory holding `-f`, `-r`, `somefile` and the directory `somedir`: `rm -v *` removed `somedir` and `somefile` (recursively, because `-r` was read as an option) and left `-f` and `-r`. `rm -v ./*` removed `./-f`, `./-r` and `./somefile` and refused `./somedir`. `cat *.txt` with a file `-n.txt` failed with `invalid option -- '.'`.

**How.**

```bash
rm -f -- ./*.tmp          # a path, never an option
cat ./*.txt
tar -cf out.tar -- *      # `./*` would prefix every archive member with ./
```

ShellCheck `SC2035` flags a bare `*` at info severity and accepts `./*` and `-- *`; a CI gate run with `--severity=warning` (or higher) does not see it (see [SH-031](../tooling/SH-031--shellcheck-in-ci.md)). Checked on ShellCheck v0.12.0: `rm -v *` and `tar -cf a.tar *` each reported SC2035, and `rm -v ./*` and `rm -v -- *` reported nothing.

**When NOT to apply.** `echo *` and `printf` (ShellCheck 0.7.2 and later do not warn for them unless the glob is the first word) and `for f in *; do` (the loop variable is not an argument list, though a later `rm "$f"` still needs `--` or `./`). Use `--` and not `./` where the `./` prefix would change the output, such as GNU `tar` member names. A command that does not accept `--` needs `./` instead.
