---
type: Best-Practice Rule
title: No aliases in scripts; use functions
description: "Define a function, never an `alias`, inside a script: non-interactive bash does not expand aliases, so the alias fails with command not found."
tags: [functions, portability]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:18.018851Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:18.018851Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52); bash 5.3; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** A script defines functions where it would otherwise define an
alias. Aliases belong in interactive startup files such as `.bashrc`.

**Why.** Bash does not expand aliases in a non-interactive shell unless
`shopt -s expand_aliases` is set, so an `alias` line in a script is accepted
and the next line that uses it fails. Where it does expand, an alias needs its
body quoted and escaped carefully and mistakes are hard to notice.
Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Although commonly seen in `.bashrc` files, aliases should be avoided in scripts.

**How.** Observed on bash 5.3 and 3.2 for a script containing
`alias hi="echo hi"` then `hi`: `alias.sh: line 2: hi: command not found`,
exit status 127. The function form works everywhere and takes arguments:

```bash
hi() { echo hi "$@"; }
hi
```

**When NOT to apply.** A file that is meant to be sourced into an interactive
shell (a user's `.bashrc` fragment or a `direnv` helper) may define aliases;
this rule covers scripts that are run.
