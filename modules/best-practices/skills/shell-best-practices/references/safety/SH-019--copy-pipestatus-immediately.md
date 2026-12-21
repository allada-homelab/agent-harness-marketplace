---
type: Best-Practice Rule
title: Copy PIPESTATUS into an array immediately after the pipeline
description: "To act on a failure of one pipeline stage, copy it on the next line with `rc=(\"${PIPESTATUS[@]}\")` and test `rc`, because any later command, `[` included, overwrites `PIPESTATUS`."
tags: [pipelines, errors]
x-bp-when: bash
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:03.934895Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:03.934895Z", x-bp-against: "Google Shell Style Guide gh-pages (c0dac57f2c52); bash 5.3; bash 4.0; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** To act differently on which stage of a pipeline failed, run `rc=("${PIPESTATUS[@]}")` as the very next command and test `rc`. Do not read `${PIPESTATUS[...]}` after any other command, `[`, `[[` and `echo` included. `PIPESTATUS` is bash-only.

**Why.** Every command resets `PIPESTATUS`, including the test that guards the error branch, so the branch inspects the wrong status. Observed identically on bash 3.2, 4.0 and 5.3: after `false | true; [ 1 ]`, `${PIPESTATUS[*]}` is `0`, and with the array copied first it is `1 0`. The same happened when `PIPESTATUS` was read inside an `if [[ -n x ]]` body.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> However, as `PIPESTATUS` will be overwritten as soon as you do any other command, if you need to act differently on errors based on where it happened in the pipe, you'll need to assign `PIPESTATUS` to another variable immediately after running the command (don't forget that `[` is a command and will wipe out `PIPESTATUS`).

**How.**

```bash
tar -cf - ./dir | gzip -c > out.tgz
rc=("${PIPESTATUS[@]}")
if (( rc[0] != 0 )); then
  err "tar failed (${rc[0]})"
elif (( rc[1] != 0 )); then
  err "gzip failed (${rc[1]})"
fi
```

The first test may use `${PIPESTATUS[0]}` directly (observed: `false | true; if [[ ${PIPESTATUS[0]} -ne 0 ]]` works on bash 3.2 to 5.3), but a second read after it does not, so copy once.

**When NOT to apply.** When only "did any stage fail" matters, `set -o pipefail` and a plain `if ! pipeline` are enough and need no array. A script that must run on POSIX `sh` has no `PIPESTATUS`; use a temporary file or a named pipe for the stage whose status matters.
