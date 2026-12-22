---
type: Best-Practice Rule
title: Declare function variables with `local`
description: "Declare every variable a function assigns with `local`, loop variables and `read` targets included, so a helper cannot overwrite its caller's variables."
tags: [functions]
x-bp-when: bash
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:03.717514Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:03.717514Z", x-bp-against: "Google Shell Style Guide gh-pages (c0dac57f2c52); bash 5.3; bash 4.0; bash 3.2; dash (debian stable-slim)"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** Inside a function, declare every variable it assigns with `local`: parameters copied from `$1`, loop variables (`for i`), `read` targets and temporaries. `local` also works in dash (observed on debian stable), but the rule is tagged for bash scripts.

**Why.** Shell variables have dynamic scope: an assignment in a function writes the caller's variable of the same name. A helper that reuses `i` corrupts the loop that called it, with no error. Observed identically on bash 3.2, 4.0 and 5.3: with `f() { i=99; }`, `for i in 1 2; do f; echo "$i"; done` prints `99` twice, and with `g() { local i; i=99; }` it prints `1` then `2`. A `read -r x` inside a function likewise overwrote the caller's `x`.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Ensure that local variables are only seen inside a function and its children by using `local` when declaring them. This avoids polluting the global namespace and inadvertently setting variables that may have significance outside the function.

**How.**

```bash
sum_args() {
  local total=0 arg
  for arg in "$@"; do
    total=$(( total + arg ))
  done
  echo "${total}"
}
```

Declare first and assign on a later line when the value comes from a command substitution ([SH-018](SH-018--separate-local-from-command-substitution.md)).

**When NOT to apply.** A function whose documented purpose is to set a global (an `init_globals` or `parse_args` that fills `OPT_*` variables); name those globals in the function's header comment. Variables a function must hand back to the caller can also be returned through stdout (`x=$(f)`), which avoids the global.
