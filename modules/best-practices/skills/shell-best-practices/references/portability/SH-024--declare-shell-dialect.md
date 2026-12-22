---
type: Best-Practice Rule
title: "Declare every shell file's dialect: a shebang with options set in the body, or a `# shellcheck shell=` directive plus a shfmt `language_dialect` for sourced files"
description: Start every script with a shebang naming its shell and set options with `set` in the body; give shebang-less sourced files `# shellcheck shell=` plus a matching shfmt `language_dialect`.
tags: [portability, shellcheck, shfmt]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:41.472741Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:41.472741Z", x-bp-against: "shellcheck v0.12.0 (5e068a5700cf); shfmt v3.15.0 (967d10da4ad3); google-shellguide gh-pages (c0dac57f2c52); debian:stable-slim"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-directive", resource: "https://www.shellcheck.net/wiki/Directive"}
  - {id: "shfmt-manual", resource: "https://github.com/mvdan/sh/blob/967d10da4ad3279b595dfe8cb514839b2c443314/cmd/shfmt/shfmt.1.scd"}
---

**What.** Every executable script starts with a shebang naming its shell
(`#!/bin/sh`, `#!/bin/bash` or `#!/usr/bin/env bash`; which path to use is a
project choice). Shell options go in `set` lines in the body, never in
shebang flags. Every sourced file without a shebang starts with
`# shellcheck shell=sh` (or `bash`), matching the shell that sources it, and
`.editorconfig` gives shfmt the same dialect for those files with
`language_dialect = posix` (or `bash`). Both are needed because shfmt ignores
the ShellCheck directive.

**Why.** Tools take the dialect from the shebang. With none, ShellCheck
reports SC2148 and its shell-specific checks do not run; shfmt falls back to
bash. Either way a bashism in a POSIX `sh` library goes unflagged. Flags on the
shebang are fragile: `#!/usr/bin/env bash -e` fails on Linux because the
kernel hands `env` the single argument `bash -e`, and `#!/bin/bash -e` is
ignored when the script is run as `bash script.sh`.
Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Executables must start with `#!/bin/bash` and minimal flags. Use `set` to set
> shell options so that calling your script as `bash script_name` does not break
> its functionality.

Source: https://www.shellcheck.net/wiki/Directive

> This is similar to a _shebang_/_hashbang/etc_, if you for any reason don't want to add one.

Source: https://github.com/mvdan/sh/blob/967d10da4ad3279b595dfe8cb514839b2c443314/cmd/shfmt/shfmt.1.scd

> Otherwise, if the input begins with a shell
> shebang like *#!/bin/sh*, that's used instead.
> If neither come up with a result, *bash* is used as a fallback.

**How.** An executable, with options in the body:

```sh
#!/usr/bin/env bash
set -euo pipefail
```

A sourced POSIX library, with no shebang (and not executable, see
[SH-001](../structure/SH-001--sourced-libraries-not-executable.md)):

```sh
# shellcheck shell=sh
log() { printf '%s\n' "$*" >&2; }
```

```ini
# .editorconfig
[*.sh]
language_dialect = posix
```

See [SH-035](../tooling/SH-035--shfmt-via-editorconfig.md) for the rest of the
shfmt setup. Observed on ShellCheck v0.12.0 and shfmt v3.15.0: a shebang-less
`lib.sh` using `[[ ]]` gives only `SC2148`; with `# shellcheck shell=sh` it
gives `SC3010`, yet shfmt still parses it as bash until the `.editorconfig`
setting is added, then reports "tried parsing as posix (parsed as posix via
EditorConfig)". On debian's `/usr/bin/env` (coreutils, Linux),
`#!/usr/bin/env bash -e` fails with `env: can't execute 'bash -e'` (rc=127).
On shfmt before 3.15 the key is `shell_variant`.

**When NOT to apply.** A file the tools can already classify needs no
directive: a `.bash` or `.bats` extension is inferred by ShellCheck, and
shfmt detects `.bashrc`, `.zshrc` and `.mksh`. A one-file repo whose only
script already has a shebang needs no `.editorconfig` entry. A shebang flag
that is not a shell option (for example `#!/usr/bin/awk -f`) is not covered
by this rule.
