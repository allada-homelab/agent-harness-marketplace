---
type: Best-Practice Rule
title: Send error messages to stderr through one err() helper
description: "Write every error or diagnostic message to stderr (`>&2`), ideally through one `err()` helper, and keep stdout for the script's real output."
tags: [errors, functions]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:03.222216Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:03.222216Z", x-bp-against: "Google Shell Style Guide gh-pages (c0dac57f2c52); bash 5.3; bash 4.0; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** Every error or diagnostic message goes to stderr, ideally through one helper such as `err()` that adds a timestamp. stdout carries only what the script produces for its caller.

**Why.** stdout is what `$(script)` and `script | next` capture. An error written there is swallowed into the caller's variable or fed to the next program, and the caller's own stderr never shows it. Observed on bash 3.2, 4.0 and 5.3: `out=$(echo "boom"; echo real)` leaves `boom` inside `out`, while `out=$(err "boom" 2>/dev/null; echo real)` captures only `real`.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> All error messages should go to `STDERR`.
>
> This makes it easier to separate normal status from actual issues.

**How.**

```bash
err() {
  echo "[$(date +'%Y-%m-%dT%H:%M:%S%z')]: $*" >&2
}

if ! do_something; then
  err "Unable to do_something"
  exit 1
fi
```

To audit, look for error-looking `echo` and `printf` lines (`error`, `fail`, `cannot`, `usage:`) that lack `>&2`.

**When NOT to apply.** Output that is the script's result even when it reports a problem, such as a `--check` mode whose findings are the product, a `--help` the user asked for (print it to stdout and exit 0), and prompts printed for an interactive user. A timestamp in the helper is a choice; a script whose stderr is already timestamped by a supervisor can drop it.
