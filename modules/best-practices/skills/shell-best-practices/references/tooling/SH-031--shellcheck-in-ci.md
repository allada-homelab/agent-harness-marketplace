---
type: Best-Practice Rule
title: Run a pinned ShellCheck over every shell script in CI and fail the build on findings
description: Run one pinned ShellCheck release in CI over every script found by extension and by shebang (ShellCheck has no `-r`), at default severity, and let its non-zero exit fail the build.
tags: [shellcheck, ci]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:29:30.786010Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:13.184487Z", x-bp-against: "ShellCheck v0.12.0 (5e068a5700cf); ShellCheck wiki master (b71ce56d22d0); Google Shell Style Guide gh-pages (c0dac57f2c52)"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:29:30.786010Z", x-bp-against: "shellcheck v0.12.0 (5e068a5700cf)"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-readme", resource: "https://github.com/koalaman/shellcheck/blob/5e068a5700cfc7e21db525029ec393626d36fbd4/README.md"}
  - {id: "shellcheck-wiki-recursiveness", resource: "https://www.shellcheck.net/wiki/Recursiveness"}
  - {id: "shellcheck-wiki-github-actions", resource: "https://www.shellcheck.net/wiki/GitHub-Actions"}
---

**What.** CI (or a pre-commit hook) runs one pinned ShellCheck version over
every shell script in the repository and fails when it exits non-zero. The
file list comes from the extension and from the shebang, because ShellCheck
has no recursive option and a `*.sh` glob misses extensionless scripts. Keep
the default severity: findings such as `SC2086` and `SC2035` report at `info`,
and a `-S warning` gate silently drops them. Pin by release tarball, by a
`koalaman/shellcheck:vX.Y.Z` image tag, or by a pinned `rev` of the
`shellcheck-precommit` hook; never by a distro's unpinned `apt install
shellcheck` or a `latest` / `stable` image.

**Why.** ShellCheck's exit status is the gate, and its documentation tells
you to pin the version so a new release's warnings do not break builds
unannounced.

Source: https://github.com/koalaman/shellcheck/blob/5e068a5700cfc7e21db525029ec393626d36fbd4/README.md

> It makes canonical use of exit codes, so you can just add a `shellcheck` command as part of the process.

> It's a good idea to manually install a specific ShellCheck version regardless. This avoids
> any surprise build breaks when a new version with new warnings is published.

Finding the scripts is the part that goes wrong. ShellCheck's wiki says it
has no `-r` and that scripts may have a `.sh` extension, none, or many
shebang forms (observed: `koalaman/shellcheck:v0.12.0 -r sc` prints
`unrecognized option '-r'` and exits 3):

Source: https://www.shellcheck.net/wiki/Recursiveness

> By default, `shellcheck` does not support a `-r` option. The reason for this is that there are different matching patterns for different files.

The wiki's own CI example, `find . -type f -name "*.sh" -exec shellcheck {} +`
(https://www.shellcheck.net/wiki/GitHub-Actions), checks only `.sh` files, so
an extensionless `bin/deploy` with `#!/usr/bin/env bash` is never linted and
the build stays green. Google's guide asks for the opposite coverage:

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> It is recommended for all scripts, large or small.

**How.** The `koalaman/shellcheck` image contains no shell, so run discovery
on the host and hand ShellCheck the list. Match `sh`, `bash`, `dash` and `ksh`
shebangs on the first line only (a README code block that begins `#!/bin/bash`
must not match), and keep `.sh` / `.bash` files with no shebang in the list so
`SC2148` asks for one. Add `.bats` files too: ShellCheck lints a `.bats` file
passed by name, `@test` blocks included.

```sh
# CI step; ShellCheck installed at a pinned release (observed: v0.12.0)
git ls-files -z | while IFS= read -r -d '' f; do
  case $f in *.sh | *.bash | *.bats) printf '%s\0' "$f"; continue ;; esac
  head -n 1 "$f" | grep -qE '^#!.*[/ ](sh|bash|dash|ksh)([[:space:]]|$)' && printf '%s\0' "$f"
done | xargs -0 shellcheck
```

With the pinned image instead of an installed binary, build the same list
newline-separated and pipe it into `--files-from=-` (v0.12.0 accepts it):

```sh
git ls-files -z | while IFS= read -r -d '' f; do
  case $f in *.sh | *.bash | *.bats) printf '%s\n' "$f"; continue ;; esac
  head -n 1 "$f" | grep -qE '^#!.*[/ ](sh|bash|dash|ksh)([[:space:]]|$)' && printf '%s\n' "$f"
done | docker run --rm -i -v "$PWD:/mnt" -w /mnt koalaman/shellcheck:v0.12.0 --files-from=-
```

Observed on `koalaman/shellcheck:v0.12.0`: a tree with `bin/envtool`
(`#!/usr/bin/env bash`), `bin/dashtool` (`#!/bin/dash`), `bin/py` (a Python
shebang), `a.sh` and a `README.md` containing a shebang line selected exactly
`a.sh`, `bin/envtool` and `bin/dashtool`; a finding made `xargs` exit 123 and
a clean tree exited 0. An older pattern such as `^#!(.*/|.*env +)(sh|bash|ksh)`
skips `#!/bin/dash`. A repository with no shell scripts at all makes `xargs`
run `shellcheck` with no files, which fails (`No files specified`, exit 123);
add that guard only if it applies. The image form, run on a tree with
`a.sh`, an extensionless `bin/tool` (`#!/usr/bin/env bash`), `t.bats` and a
`README.md` holding a shebang in a code block, linted the first three and not
the README, and exited 1 on their findings.

**When NOT to apply.** Vendored or generated scripts you do not own: leave
them out of the list with a pathspec such as `git ls-files -z ':!third_party'`
rather than lowering the severity for everything. A legacy repository with
hundreds of findings may adopt the gate in steps (first `-S error`, then lower
it), but treat that as a dated migration, not the steady state.
