---
type: Best-Practice Rule
title: Unpack untrusted packages with `head`/`tail` and `tar`
description: Unpack untrusted packages with `head`/`tail` and `tar`, aborting on unsafe paths or symlinks, never `qbuild --extract` or by running the file.
tags: [supply-chain, input-validation]
x-bp-when: vendor-patch
---

**What.** To inspect a `.qpkg` you did not build, read the offsets from its
header (`script_len`, the `expr $script_len + N` line, the `f.seek(N)` data
length), cut the sections out with `head -c` / `tail -c`, validate archive
member paths **and** symlink targets before extraction — aborting with
`exit 1` on any unsafe entry — and extract as an unprivileged user into an
empty directory. Never run the file, and never use `qbuild --extract` on it.

**Why.** A `.qpkg` is a shell script followed by its payloads, so running it
runs the vendor's installer. `qbuild --extract` is not safe either: its
`extract_qpkg` pulls shell lines out of the package header with `sed` and
`eval`s them, which runs arbitrary code from the package. Logging a warning
on `..` or absolute paths without aborting (or failing to inspect symlinks
that point outside the target directory) still lets a malicious tarball write
outside `data/`.

**How.**

```sh
set -eu
q=app.qpkg
S=$(grep -a -m1 -oE '^script_len=[0-9]+' "$q" | cut -d= -f2)
C=$(grep -a -m1 -oE 'expr \$script_len \+ [0-9]+' "$q" | grep -oE '[0-9]+$')
N=$(grep -a -m1 -oE 'f\.seek\([0-9]+\)' "$q" | grep -oE '[0-9]+')

# Control payload is a single-member outer tar wrapping control.tar.gz.
tail -c +$((S + 1)) "$q" | head -c "$C" | tar -xO > control.tar.gz

# Data payload is usually gzip (.tar.gz), but some QPKGs use .7z or .tar.xz;
# inspect with `file data.payload` before picking tar/7z flags.
tail -c +$((S + C + 1)) "$q" | head -c "$N" > data.tar.gz

# Abort on absolute paths, parent traversal, or symlinks pointing to / or ..
if tar -tzf data.tar.gz | grep -qE '^/|(^|/)\.\.(/|$)'; then
    echo "unsafe member path in data.tar.gz" >&2
    exit 1
fi
if tar -tvzf data.tar.gz | awk '$1 ~ /^l/ { print $NF }' | grep -qE '^/|(^|/)\.\.(/|$)'; then
    echo "unsafe symlink target in data.tar.gz" >&2
    exit 1
fi

mkdir -p data
tar -xzf data.tar.gz -C data --no-same-owner --no-same-permissions
```

The remaining bytes after the data archive are the signature area and the
QDK tail. Run the same path and symlink checks on `control.tar.gz` before
extracting it.

**When NOT to apply.** Packages you built yourself in CI can use
`qbuild --query` and `--extract` (QPKG-006).
