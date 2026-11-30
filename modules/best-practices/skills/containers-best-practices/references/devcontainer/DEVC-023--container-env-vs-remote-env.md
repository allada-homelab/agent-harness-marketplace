---
type: Best-Practice Rule
title: "`containerEnv` for anything non-editor processes need; `remoteEnv` only for editor/tool sessions"
description: "`containerEnv` reaches every process (`docker exec`, agents); `remoteEnv` only tool-spawned ones; `${containerEnv:VAR}` is valid only in `remoteEnv`."
tags: [environment-variables, configuration]
x-bp-when: devcontainer
---

**What.** `containerEnv` is set on the Docker container itself, so
**every** process sees it: `docker exec`, `devcontainer exec`, coding
agents, services started by entrypoints. `remoteEnv` is applied only to
processes the dev container tool spawns (the editor's server and
terminals, lifecycle commands, `devcontainer exec`). Put variables in
`containerEnv` unless they must be computed from the running container's
environment. `${containerEnv:VAR}` is valid **only** in `remoteEnv`.

**Why.**

- An agent or script started with plain `docker exec` never sees
  `remoteEnv`. `SSH_AUTH_SOCK`, `UV_PYTHON_PREFERENCE` or a `PATH` addition
  set there works in the editor terminal and silently doesn't in the
  agent's shell.
- `${containerEnv:VAR}` is resolved after the container is running,
  and only for `remoteEnv`. Inside `containerEnv` it is not substituted,
  so `"PATH": "${containerEnv:PATH}:/opt/tool/bin"` in `containerEnv`
  sets a broken `PATH` on the container (no `/usr/bin`) and
  every process loses its tools.
- The spec itself says: "We recommend using containerEnv (over remoteEnv)
  as much as possible since it allows all processes to see the variable
  and isn't client-specific." The trade-off: `containerEnv` is static for
  the life of the container — changing it needs a rebuild.

**How.**

```jsonc
{
  "containerEnv": {
    "SSH_AUTH_SOCK": "/ssh-agent.sock",     // seen by docker exec / agents too
    "UV_LINK_MODE": "copy"
  },
  "remoteEnv": {
    // needs the container's own PATH — only valid here
    "PATH": "${containerEnv:PATH}:/home/vscode/.local/bin"
  }
}
```

If non-editor processes also need a `PATH` addition, set it in the image
(`ENV PATH=/opt/tool/bin:$PATH`) instead, where the base `PATH` is known.

Cite: [json_reference — containerEnv / remoteEnv](https://containers.dev/implementors/json_reference/#general-properties),
[json_reference — `${containerEnv:VAR}` is a remoteEnv-only variable](https://containers.dev/implementors/json_reference/#variables-in-devcontainerjson),
[CLI — containerEnv substituted from host env only (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/devContainersSpecCLI.ts#L525),
[`${containerEnv:…}` resolved for remoteEnv after start](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-common/injectHeadless.ts#L345-L347).

**When NOT to apply.** Values that are deliberately editor-only, or that
change often enough that a rebuild per change is unacceptable — those
belong in `remoteEnv`, with the understanding that `docker exec` won't
see them.
