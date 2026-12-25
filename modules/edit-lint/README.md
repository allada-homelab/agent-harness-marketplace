# edit-lint

A `PostToolUse` hook on `Edit|Write`. After each edit it runs the one linter that
fits the edited file and hands the findings back to the agent as context, so a
broken script or manifest is caught on the turn that wrote it instead of in CI.

**Only what the edit caused.** shellcheck, actionlint and kubeconform also run on
the text from before the edit, at the same time, and a finding that was already
there is left out. An `error` of shellcheck is told after every edit until it is
gone. So no message means "this edit added nothing", not "the file is clean".
When the old text is unknown (a new file; on pi and dsh also a deletion or a
`Write`), everything is told. The other linters always tell everything about the
file.

| File | Linter | Notes |
|---|---|---|
| `.sh` `.bash` `.ksh`, or no extension with an sh/bash/dash/ksh shebang | `shellcheck -S warning` | zsh is skipped — shellcheck refuses it |
| `.github/workflows/*.yml` | `actionlint` | runs from the repo root so `.github/actionlint.yaml` applies |
| YAML with top-level `apiVersion:` and `kind:` | `kubeconform -ignore-missing-schemas` | adds the Datree CRD catalog; skips anything containing `{{` (Helm/Jinja); schemas are cached under `$XDG_CACHE_HOME/edit-lint/` |
| `.js` `.mjs` `.cjs` | `node --check` | skipped in React/Preact/Solid projects and their workspaces (JSX in `.js`) |
| `.ts` `.mts` `.cts` under a `tsconfig.json` | `tsc --noEmit --incremental` | `tsc` of the project or its monorepo root preferred; only errors in the edited file are reported |

It never blocks and always exits 0. A linter that is not installed, takes too long
(5 s; 25 s for tsc) or fails for its own reasons (bad config, no
network for schemas) is named once per session, so that silence is not read as
"clean". So is a `tsconfig.json` that does not cover the edited file, for example
one that only names others, and a TypeScript project whose packages are not
installed. Install the linters you want; the hook never installs anything.

**Not covered:** files changed through Bash (`sed`, a heredoc, a script), and
Ansible files: ansible-lint runs the rules that the edited repo names.

**In a repo you do not trust:** on pi and dsh `tsc` comes from the
`node_modules` of the repo or of a folder above it, so it runs code from there. kubeconform asks GitHub for the
schema of each kind, so the names of private resource kinds leave the machine.

**JS/TS on Claude Code.** When `CLAUDECODE=1` the JS and TS rows are skipped:
Claude gets those diagnostics from the official `typescript-lsp` plugin, so this
hook would only repeat them more slowly. pi and dsh have no LSP, so they get the
`node --check` / `tsc` pass instead.

## Install

- Claude Code: `/plugin install edit-lint@agent-harness-marketplace`
- pi and dsh: enable the module; the harness hook runner discovers
  `hooks/hooks.json` in every installed module.

## Test

`bin/check.sh` runs `test/test_edit_lint.py` (stub linters on `PATH`, so it needs
none of them installed).
