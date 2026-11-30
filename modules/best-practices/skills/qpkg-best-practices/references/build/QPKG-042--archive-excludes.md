---
type: Best-Practice Rule
title: Exclude VCS and build leftovers from the data archive
description: Exclude `.git` and build leftovers with `--exclude`; qbuild excludes only `.svn`.
tags: [packaging, supply-chain]
---

**What.** Build with `--exclude` (or `QDK_RSYNC_EXCLUDE` /
`QDK_RSYNC_EXCLUDE_FROM`) for `.git`, editor and build leftovers, and test
fixtures in the package tree, and check the listing of the built data archive
for them.

**Why.** `qbuild` copies `shared/` and the architecture directories with
`rsync --exclude=.svn` and nothing else (`sync_files` in `bin/qbuild`, QDK
2.5.3); the 2011 Cookbook recipe "Source code repository meta files are
included in package" was written for Subversion. A `.git` directory inside
the tree ships to every NAS with its full history, which can include removed
secrets; the same leak in images is
[SEC-013](../../../containers-best-practices/references/security-build/SEC-013--git-directory-in-image.md)
in `containers-best-practices`.

**How.**

```sh
qbuild --strict --exclude .git --exclude '*.swp' --exclude tests/
# or once, in qpkg.cfg (qbuild sources it):
# QDK_RSYNC_EXCLUDE="--exclude=.git --exclude=*.swp --exclude=tests/"
```

Check the result on a package you built yourself (QPKG-036 for anyone
else's): `qbuild --extract build/myapp_1.4.2_x86_64.qpkg out/` then
`tar -tzf out/data.tar.gz | grep -E '(^|/)\.git(/|$)'` must print nothing.

**When NOT to apply.** A package tree kept outside the repository, assembled
by CI from build outputs only, has nothing to exclude.
