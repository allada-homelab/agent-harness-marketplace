---
type: Best-Practice Rule
title: "Layout: includes, `set` and constants, then all functions, then `main` as the last function, then `main \"$@\"`"
description: In a script with functions, put only includes, `set` lines and constants before them, keep no executable code between functions, make `main` the last function, and end the file with `main "$@"`.
tags: [layout, functions]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:11.867773Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:11.867773Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52); bash 5.3; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** A script that defines at least one function is laid out in this
order: shebang and header comment, includes (`source`), `set` options and
constants, every function, with `main` the bottom-most, and a final
non-comment line `main "$@"`. No other executable code sits between the
functions.

**Why.** Code hidden between function definitions makes the script hard to
follow and surprises whoever debugs it. Putting the main flow in `main` also
lets it use `local` variables, which fail outside a function.
Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Don't hide executable code between functions. Doing so makes the code difficult to follow
> and results in nasty surprises when debugging.

> In order to easily find the start of the program, put the main program in a
> function called `main` as the bottom-most function.

**How.**

```bash
#!/bin/bash
#
# Rotate the nightly logs.

set -euo pipefail
readonly LOG_DIR=/var/log/nightly

rotate() {
  local file
  for file in "$LOG_DIR"/*.log; do
    gzip -- "$file"
  done
}

main() {
  local keep=$1
  rotate
}

main "$@"
```

Observed on bash 5.3 and 3.2: `local x=1` at file scope prints
`local: can only be used in a function` and returns 1, so a flat script cannot
scope its variables.

**When NOT to apply.** A short, linear script with no other function needs no
`main`. A file that is only sourced as a library has no `main` and ends with
its last function.
