---
type: Best-Practice Rule
title: Cross-platform mount paths use `${localEnv:HOME}${localEnv:USERPROFILE}`
description: Cross-platform host mount paths use `${localEnv:HOME}${localEnv:USERPROFILE}`; an empty or missing bind source is a hard mount error, and `${localEnv:VAR:default}` covers only an unset variable.
tags: [filesystem, compatibility]
x-bp-when: devcontainer
---

**What.** When you need to bind-mount a path from the host home directory
(SSH keys, AWS credentials, dotfiles), construct the source path by
concatenating both `HOME` and `USERPROFILE` env vars. Normally one is
set per OS, so the concatenation produces a valid path on each platform
(see the Git Bash caveat below).

**Why.** Linux/macOS use `HOME`; Windows uses `USERPROFILE`. An unset
`${localEnv:VAR}` substitutes as the empty string, so plain
`${localEnv:HOME}` on Windows turns `source=${localEnv:HOME}/.aws` into
`source=/.aws` — a nonexistent path, and the container fails to start
(`bind source path does not exist`). A variable that makes the *whole*
source empty (`source=${localEnv:SSH_AUTH_SOCK}` with the var unset) is a
hard `docker run` error: `invalid value for 'source': value is empty`.
Either way the container never comes up. Plain `${localEnv:USERPROFILE}`
has the symmetric problem on Linux/macOS.

For a variable that may be unset, give a default with
`${localEnv:VAR:default}`. The default applies only when the variable is
**unset**; a variable set to the empty string still substitutes as empty
(devcontainers CLI `variableSubstitution.ts`). So a fail-loud check in
`initializeCommand` is still worth having for set-but-empty values.

**How.**

```jsonc
{
  "mounts": [
    // good — works on Linux, macOS, AND Windows
    "source=${localEnv:HOME}${localEnv:USERPROFILE}/.ssh/known_hosts,target=/home/vscode/.ssh/known_hosts,type=bind,readonly",
    "source=${localEnv:HOME}${localEnv:USERPROFILE}/.aws,target=/home/vscode/.aws,type=bind,readonly"
  ]
}
```

```jsonc
// bad — HOME unset on Windows ⇒ source=/.ssh/known_hosts ⇒ container fails to start
"source=${localEnv:HOME}/.ssh/known_hosts,target=/home/vscode/.ssh/known_hosts,type=bind,readonly"
```

```jsonc
// may-be-unset variable: default to a harmless path instead of an empty source
"source=${localEnv:SSH_AUTH_SOCK:/dev/null},target=/ssh-agent.sock,type=bind"
```

A bind source must exist, so create it on the host in `initializeCommand`
(e.g. `touch` the file) when it may be missing.

This pattern appears verbatim in the
[spec's json_reference example](https://containers.dev/implementors/json_reference/#variables-in-devcontainerjson)
(under "Variables in devcontainer.json"), so it's documented — but it's
a **workaround**, not a clean primitive. Cite for the default syntax:
[json_reference — `${localEnv:VARIABLE_NAME:default_value}`](https://containers.dev/implementors/json_reference/#variables-in-devcontainerjson),
[CLI variableSubstitution.ts L142-L154 (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-common/variableSubstitution.ts#L142-L154). Spec issue
[devcontainers/spec#335](https://github.com/devcontainers/spec/issues/335)
tracks adding a proper `${localEnv:HOME_OR_USERPROFILE}` variable.

**Important caveat — Git Bash / MSYS / Cygwin on Windows.** Under these
shells, **both** `HOME` *and* `USERPROFILE` are set:

```
HOME=/c/Users/jdoe          # MSYS-style path
USERPROFILE=C:\Users\jdoe   # Native Windows path
```

The concatenation becomes `/c/Users/jdoeC:\Users\jdoe` — an invalid
path, so the mount fails. If your
team uses Git Bash on Windows, prefer an explicit branching strategy in
host-side setup scripts, or wait for the spec primitive to land.

Same trick applies to `runArgs` and any other field that takes a host
path.

**When NOT to apply.** When your team is single-OS and you know the file
will never be opened on the other family. The concatenation is harmless
in that case — keep it as future-proofing. Also: when contributors use
Git Bash / MSYS — see caveat above.
