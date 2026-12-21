---
type: Best-Practice Rule
title: Create temporary files and directories with `mktemp`, never from `$$`, a fixed path or a timestamp
description: "Create every temporary file or directory with `mktemp` (prefer one `mktemp -d \"${TMPDIR:-/tmp}/name.XXXXXX\"` directory per run), never a path built from `$$`, a fixed name or a timestamp."
tags: [security, portability]
generated: {by: "agent:claude-code", at: "2026-12-21T10:49:28.334561Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T10:49:28.334561Z", x-bp-against: "coreutils manual 9.7; GNU mktemp 9.7 (debian:stable-slim); BusyBox 1.38 mktemp (bash:5.3 image)"}
  - {by: "agent:claude-code", at: "2026-12-21T10:51:17.587926Z", x-bp-against: "coreutils manual 9.12 (mktemp section prose identical to 9.7); GNU mktemp 9.7 (debian:stable-slim); BusyBox 1.38 mktemp (bash:5.3 image)"}
sources:
  - {id: "coreutils-manual", resource: "https://github.com/coreutils/coreutils/blob/c0f8514d989184921d9b12a4d103a7b23abc5af8/doc/coreutils.texi"}
---

**What.** A script that needs scratch space calls `mktemp` and uses the path
it prints. If it needs several files, it makes one directory with `mktemp -d`
and puts them inside. It never builds the name itself from `$$`, `$RANDOM`, a
date or a fixed string under `/tmp`.

**Why.** A self-built name can be guessed, and two runs can collide. The
coreutils manual explains why:

Source: https://github.com/coreutils/coreutils/blob/c0f8514d989184921d9b12a4d103a7b23abc5af8/doc/coreutils.texi

> Older scripts used to create temporary files by simply joining the
> name of the program with the process id (`$$`) as a suffix.
> However, that naming scheme is easily predictable, and suffers from a
> race condition where the attacker can create an appropriately named
> symbolic link, such that when the script then opens a handle to what
> it thought was an unused file, it is instead modifying an existing
> file.

> When creating a file, the resulting file has read and write
> permissions for the current user, but no permissions for the group or
> others; these permissions are reduced if the current umask is more
> restrictive.

In a container `$$` is not even unique. Two separate `docker run --rm
bash:5.3 bash -c 'echo $$'` runs both printed `pid=1`, so two containers
that share a mounted `/tmp` pick the same `/tmp/job.$$`.

`mktemp` behaves the same in GNU coreutils 9.7 (debian:stable-slim) and
BusyBox 1.38 (the `bash:5.3` image). Under `umask 022`, `mktemp` gave a
file with mode 600, and `mktemp -d` and `mktemp -d "${TMPDIR:-/tmp}/job.XXXXXX"`
gave directories with mode 700.

**How.**

```bash
tmp=$(mktemp -d "${TMPDIR:-/tmp}/myjob.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT     # or a cleanup function, see SH-042
sort input > "$tmp/sorted"
```

The explicit template honors `$TMPDIR` and gives the directory a name you can
recognize in a listing. Register the cleanup trap
right after the `mktemp` call
([SH-042](../safety/SH-042--trap-exit-cleanup.md)).

**When NOT to apply.**
- **Bats tests.** Use `$BATS_TEST_TMPDIR`
  ([SH-023](../safety/SH-023--bats-test-tmpdir.md)).
- **A deliberately fixed path** that other processes must find, such as a
  lock file or a socket. Put it in a directory only its owner can write, not
  directly in world-writable `/tmp`.
