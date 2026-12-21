---
type: Best-Practice Rule
title: Let ShellCheck follow sourced files instead of disabling SC1090 and SC1091
description: For scripts that `source` repository files, set `external-sources=true` and `source-path=SCRIPTDIR` in `.shellcheckrc` (or a `# shellcheck source=SCRIPTDIR/...` directive) instead of `disable=SC1090,SC1091`.
tags: [shellcheck]
x-bp-when: sourced
generated: {by: "process:rules-sweep", at: "2026-12-21T10:27:13.395979Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:13.395979Z", x-bp-against: "ShellCheck v0.12.0 (5e068a5700cf); ShellCheck wiki master (b71ce56d22d0)"}
sources:
  - {id: "shellcheck-wiki-directive", resource: "https://www.shellcheck.net/wiki/Directive"}
  - {id: "shellcheck-wiki-integration", resource: "https://www.shellcheck.net/wiki/Integration"}
---

**What.** A script that sources another file in the repository is checked
with that file followed. Put `external-sources=true` and
`source-path=SCRIPTDIR` in the root `.shellcheckrc`. Where the path is built
at run time and ShellCheck cannot guess it, put
`# shellcheck source=SCRIPTDIR/../lib/lib.sh` on the line above the `source`.
Do not write `# shellcheck disable=SC1090,SC1091` to make the notes go away.

**Why.** By default ShellCheck does not open a sourced file, so it cannot see
the variables and functions that file defines. Disabling `SC1091` hides that
the check is blind rather than making it see.

Source: https://www.shellcheck.net/wiki/Integration

> ShellCheck will by default not follow such include statements (unless specified on the command-line), in case a hostile script tries to `source /dev/zero` to DoS the system, or `source ~/.ssh/id_rsa` to try to crash with an interesting message.

Following is a trust decision you make once for your own repository:

Source: https://www.shellcheck.net/wiki/Directive

> `external-sources=false` disables this, which is the default.
> In `.shellcheckrc` set `external-sources=true` to enable it globally.\
> _(Individual script files can **disable** but not enable this option.)_

Observed on `koalaman/shellcheck:v0.12.0`, with `lib/lib.sh` defining
`name=world` and `greet()` and `bin/*.sh` sourcing it then echoing `"$name"`:

| Setup | Result |
|---|---|
| no rc, `source ../lib/lib.sh` | `SC1091` (not following) and `SC2154` (`name` referenced but not assigned), exit 1 |
| `# shellcheck disable=SC1091` | `SC1091` gone, **`SC2154` remains**, exit 1 |
| `-x` alone, run from the repo root | `SC1091`: the relative path resolves against the working directory, exit 1 |
| rc `external-sources=true` only | still `SC1091` (`../lib/lib.sh` does not exist relative to the working directory), exit 1 |
| rc `external-sources=true` + `source-path=SCRIPTDIR` | clean, exit 0 |
| rc `source-path=SCRIPTDIR` only | `SC1091` (not following), exit 1 |
| `# shellcheck external-sources=true` inside the script | `SC1144`: only `.shellcheckrc` can enable it |
| `# shellcheck source=SCRIPTDIR/../lib/lib.sh` + rc `external-sources=true` | clean, exit 0 |

So both rc keys are needed for a plain `source ../lib/lib.sh`. The `source=`
directive carries its own `SCRIPTDIR/` base and needs only `external-sources`.

**How.**

```sh
# .shellcheckrc
external-sources=true
source-path=SCRIPTDIR
```

```bash
#!/usr/bin/env bash
# shellcheck source=SCRIPTDIR/../lib/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/../lib/lib.sh"
```

With the rc above ShellCheck also resolved
`source "$(dirname "${BASH_SOURCE[0]}")/../lib/lib.sh"` (and the `"$0"` form)
with no directive in my run; add the directive when it does not (a path
built from a variable).

**When NOT to apply.** Linting untrusted scripts, for example in a service
that accepts arbitrary uploads: following includes lets a hostile script point
ShellCheck at files on the machine running it, which is why the default is
off. A `source` of a file that exists only on the target machine (a system
file such as `/etc/os-release`, or a per-host config) cannot be followed; use
`# shellcheck source=/dev/null` on that one line, with the reason beside it,
and keep the repository-wide setting on.
