---
type: Best-Practice Rule
title: Scope each ShellCheck disable to the narrowest command and give the reason beside it
description: Put each `# shellcheck disable=SCnnnn` directly above the one command it targets with its reason beside it, and file-wide directives right after the shebang; a directive covers only the first command of `a; b`.
tags: [shellcheck]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:27:13.497083Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:13.497083Z", x-bp-against: "ShellCheck v0.12.0 (5e068a5700cf); ShellCheck wiki master (b71ce56d22d0)"}
sources:
  - {id: "shellcheck-wiki-directive", resource: "https://www.shellcheck.net/wiki/Directive"}
  - {id: "shellcheck-wiki-ignore", resource: "https://www.shellcheck.net/wiki/Ignore"}
---

**What.** Every `# shellcheck disable=` carries its reason (after the codes
on the same line, or on the line above) and sits directly above the single
command it targets. A directive meant for the whole file goes immediately
after the shebang, before the first command. Never put several commands after
a directive joined by `;` and expect them all to be covered.

**Why.** Where a directive sits decides what it covers, and a misplaced one
fails silently in either direction.

Source: https://www.shellcheck.net/wiki/Directive

> Directives that replace or are immediately after the shebang apply to the entire script.\
> Otherwise, they are scoped to the command that follows it _(including compound commands like function definitions, loops, and case statements)_.

Source: https://www.shellcheck.net/wiki/Ignore

> NB: As noted in bug report [3448](https://github.com/koalaman/shellcheck/issues/3448) directives only apply to the first in a concatenated series, e.g., in `command1; command2; command3`, only `command1` is affected by a `# shellcheck disable=SC####` directive.

Documenting the directive is what lets a reviewer re-judge it later; the
wiki says "It is recommended to add a comment to document why a specific
directive was used."

Observed on `koalaman/shellcheck:v0.12.0` (each file starts `#!/bin/bash`):

- Header comment lines, then `# shellcheck disable=SC2086 # reason` directly
  after them, then `echo $1` and `echo $2`: no findings, exit 0. The directive
  is file-wide, and a trailing `# reason` on the directive line is accepted.
- `set -u`, then the directive, then `echo $1; echo $2` and, on the next line,
  `echo $3`: `SC2086` on `$2` and on `$3`; only `$1` is suppressed.
- `set -u`, then `# shellcheck disable=SC2086`, then `true`, then
  `echo $1`: `SC2086` is reported. The directive covered only `true`, so a
  developer who meant "whole file" got a one-command suppression.
- The same directive, placed above a function definition, covered both
  commands inside the function and not the call after it.

**How.**

```bash
#!/bin/bash
# shellcheck disable=SC2016 # file-wide: the sed programs below are single-quoted on purpose
set -euo pipefail

# shellcheck disable=SC2086 # $flags is a space-separated list; splitting is wanted
run_tool $flags "$input"
```

The file-wide line only works as the first thing after the shebang (comments
may come between). Put `set -u` or any other command above it and it silently
shrinks to the next command, as in the third observation.

**When NOT to apply.** A rule you have decided to turn off for the whole
repository does not belong in each file: put it in the root
`.shellcheckrc` ([SH-032](SH-032--root-shellcheckrc.md)). A vendored script
you cannot edit should be left out of the lint run
([SH-031](SH-031--shellcheck-in-ci.md)) rather than given a blanket directive.
