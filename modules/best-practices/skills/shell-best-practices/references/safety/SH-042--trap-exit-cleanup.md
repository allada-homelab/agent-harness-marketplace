---
type: Best-Practice Rule
title: Clean up in one `trap … EXIT` handler, and add `INT`/`TERM` traps that call `exit` when the script may run under `sh`
description: "Do all cleanup from a single `trap cleanup EXIT`, set right after the first resource is created; under `sh` (dash) also trap `INT` and `TERM` with `exit 130` / `exit 143`, because dash skips the EXIT trap on a signal."
tags: [errexit, portability]
generated: {by: "agent:claude-code", at: "2026-12-21T10:49:39.037153Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T10:49:28.234628Z", x-bp-against: "bash manual 5.3; bash 3.2, 4.0, 4.3, 4.4, 5.3; dash 0.5.12 (debian:stable-slim)"}
  - {by: "agent:claude-code", at: "2026-12-21T10:49:39.037153Z", x-bp-against: "bash manual 5.3; bash 3.2, 4.0, 4.3, 4.4, 5.3; dash 0.5.12 (debian:stable-slim)"}
sources:
  - {id: "bash-manual", resource: "https://git.savannah.gnu.org/cgit/bash.git/tree/doc/bashref.texi?h=bash-5.3"}
---

**What.** Put cleanup in one function and register it once with
`trap cleanup EXIT`, immediately after the first temporary file, directory or
background job exists. A script that may run under `sh` also sets
`trap 'exit 130' INT` and `trap 'exit 143' TERM`, so a signal goes through
the EXIT trap as well.

**Why.** Cleanup written at the end of the script is skipped by every early
`exit`, every `set -e` failure and every Ctrl-C. The manual defines the EXIT
trap:

Source: https://git.savannah.gnu.org/cgit/bash.git/tree/doc/bashref.texi?h=bash-5.3

> If a sigspec
> is `0` or `EXIT`, action is executed when the shell exits.

Observed on bash 3.2, 4.0, 4.3, 4.4 and 5.3 with `trap "echo cleanup" EXIT`:

- The trap ran at the normal end of the script.
- After `exit 3` it ran, and the status stayed 3.
- After a `false` under `set -e` it ran, and the status was 1.
- On `kill -TERM $$` (status 143) and `kill -INT $$` (status 130) it ran too.

dash 0.5.12 ran it in the first three cases but **not** on `TERM` or
`INT`. With `trap "exit 143" TERM` added, dash ran the EXIT trap on `TERM`,
and bash still ran it once.

A second `trap … EXIT` replaces the first: `trap "echo first" EXIT; trap
"echo second" EXIT` printed only `second` in every shell above. Two
resources registered that way leak the first. One function that cleans up
everything avoids that.

**How.**

```bash
#!/usr/bin/env bash
set -euo pipefail

tmp=$(mktemp -d "${TMPDIR:-/tmp}/build.XXXXXX")
cleanup() {
  rm -rf -- "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT   # needed for dash; harmless in bash
trap 'exit 143' TERM

curl -fsSL "$url" -o "$tmp/pkg.tgz"
tar -xzf "$tmp/pkg.tgz" -C "$tmp"
```

Single-quote the trap text, or use a function name, so that variables expand
when the trap runs and not when it is set (ShellCheck `SC2064`). Create
temporary paths with `mktemp`
([SH-043](../security/SH-043--mktemp-for-temp-files.md)).

**When NOT to apply.**
- **A sourced library.** An EXIT trap there replaces the caller's (observed:
  only the library's trap ran). Expose a
  cleanup function and let the executable register it.
- **Bats tests.** Use `$BATS_TEST_TMPDIR`
  ([SH-023](SH-023--bats-test-tmpdir.md)), which bats removes itself.
