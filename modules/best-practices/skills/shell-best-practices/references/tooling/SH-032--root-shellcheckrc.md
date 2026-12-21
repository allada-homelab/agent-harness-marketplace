---
type: Best-Practice Rule
title: Commit project-wide ShellCheck settings in a root .shellcheckrc and enable optional checks by name
description: Put project-wide ShellCheck `disable=`, `enable=`, `source-path=` and `external-sources=` in a committed root `.shellcheckrc`, not in `SHELLCHECK_OPTS` or `~/.shellcheckrc`, and never `enable=all`.
tags: [shellcheck, ci]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:29:40.645746Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:13.296721Z", x-bp-against: "ShellCheck v0.12.0 (5e068a5700cf); ShellCheck wiki master (b71ce56d22d0)"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:29:40.645746Z", x-bp-against: "wording only, no behavior change"}
sources:
  - {id: "shellcheck-wiki-directive", resource: "https://www.shellcheck.net/wiki/Directive"}
  - {id: "shellcheck-wiki-ignore", resource: "https://www.shellcheck.net/wiki/Ignore"}
  - {id: "shellcheck-wiki-optional", resource: "https://www.shellcheck.net/wiki/Optional"}
---

**What.** Project-wide ShellCheck settings (`disable=`, `enable=`,
`source-path=`, `external-sources=`) live in one `.shellcheckrc` committed at
the repository root. They do not live in `SHELLCHECK_OPTS`, in a developer's
`~/.shellcheckrc`, or copied into a `# shellcheck disable=` line in every
file. Optional checks are switched on by name (`enable=require-double-brackets`,
`enable=deprecate-which`), never with `enable=all` or `-o all`. When ShellCheck
runs in a container, mount the repository root so the file is visible.

**Why.** A containerised ShellCheck cannot see the home directory, so a
per-user rc makes CI and laptops disagree. The wiki says so directly:

Source: https://www.shellcheck.net/wiki/Directive

> `shellcheck` will only be able to look for files that
> are **mounted in the container**, so `~/.shellcheckrc` can not be accessed nor read.

Optional checks are opinions, not a stricter level:

Source: https://www.shellcheck.net/wiki/Optional

> Optional checks are more subjective rather than more comprehensive, and may conflict with each other.

So `enable=all` produces a gate that cannot be satisfied and a diff of style
findings nobody chose. Project-wide suppression belongs in one reviewed
place (https://www.shellcheck.net/wiki/Ignore: "you can create a file
`.shellcheckrc` in your home directory (or your project's base directory)").

Observed on `koalaman/shellcheck:v0.12.0`:

- `echo $1` in `t.sh` exits 1 with `SC2086`; with `disable=SC2086` in a root
  `.shellcheckrc` it exits 0, and so does `sub/t.sh` in a subdirectory.
- A `.shellcheckrc` in a host home directory that is not mounted has no
  effect: `SC2086` still fires.
- `enable=deprecate-which` plus `enable=require-double-brackets` adds exactly
  `SC2230` and `SC2292` to a `#!/bin/bash` script using `which` and `[ ]`.
  `enable=all` adds those and `SC2250` (`require-variable-braces`) on every
  `"$x"`.
- That two optional checks can contradict each other rests on the wiki quote
  above; no such pair was reproduced.

**How.**

```sh
# .shellcheckrc (repository root, committed)
shell=bash
enable=require-double-brackets
enable=deprecate-which
disable=SC2016   # reason: single quotes are intentional in the sed scripts here
```

`shellcheck --list-optional` prints every optional check with its name,
code, an example and its fix; copy names from there.

**When NOT to apply.** A single-file script with no repository around it can
carry its rules as directives after the shebang (see
[SH-034](SH-034--narrow-shellcheck-disables.md)). A monorepo whose
sub-projects genuinely need different settings may put a `.shellcheckrc` at
each sub-project root. ShellCheck uses only the first file it finds walking up
from the script, so a nested file replaces the root one instead of adding to it
(observed: a root `disable=SC2086` did not apply under a directory with its own
`.shellcheckrc`), and each nested file must repeat the shared settings. A one-off
local run may use `-o all` to see what is available, which is what the
Optional page itself suggests it is for; it is not a gate.
