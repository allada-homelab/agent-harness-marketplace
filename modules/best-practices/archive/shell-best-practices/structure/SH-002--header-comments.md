---
type: Best-Practice Rule
title: File header comment, and header comments on library and non-obvious functions
description: Start every script with a purpose comment, and put a Globals/Arguments/Outputs/Returns comment above every library function and every function that is not both obvious and short.
tags: [functions, layout]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:11.655613Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:11.655613Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52)"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** Every script starts with a comment saying what the file does.
Every function in a library, and any other function that is not both obvious
and short, has a comment directly above it giving a description, the globals
it reads or changes, its arguments, what it prints to stdout or stderr, and any
return status other than the last command's.

**Why.** Without the comment a caller cannot tell which globals a function
changes or what it prints unless they read the body; in a sourced library that
means reading every function before using one.
Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Any function that is not both obvious and short must have a function header
> comment. Any function in a library must have a function header comment
> regardless of length or complexity.

**How.** Google's template, which lists only the sections that apply:

```bash
#!/bin/bash
#
# Perform hot backups of Oracle databases.

#######################################
# Cleanup files from the backup directory.
# Globals:
#   BACKUP_DIR
# Arguments:
#   Age in days; older files are removed.
# Outputs:
#   Writes each removed path to STDOUT.
# Returns:
#   1 if BACKUP_DIR is unset, otherwise the status of the last rm.
#######################################
cleanup() {
  [[ -n "${BACKUP_DIR:-}" ]] || return 1
  find "${BACKUP_DIR}" -type f -mtime "+$1" -print -delete
}
```

**When NOT to apply.** A function that is both obvious and short in a
non-library script (a one-line `err() { echo "$*" >&2; }`) needs no header,
and an empty Globals or Outputs section is left out rather than written as
"None". A generated script takes its header from the generator.
