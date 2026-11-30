---
type: Best-Practice Rule
title: Headless configs must do what the editor does for you
description: "Configs started headless (CLI, CI, agents) must do what VS Code does for you: agent forwarding, gitconfig, known_hosts, port forwarding, GPG."
tags: [dev-environment, auth]
x-bp-when: devcontainer
---

**What.** VS Code's Dev Containers extension performs several setup steps
that are **not** part of the spec and that the devcontainer CLI does not
do. A config that is ever started without the editor — `devcontainer up`
from a script, CI, coding agents via `devcontainer exec` / `docker exec`
— must implement them itself.

| Behavior | VS Code | devcontainer CLI | What the config must do |
|---|---|---|---|
| SSH agent forwarding | automatic when a host agent runs, for its own processes | never | bind the agent socket + `containerEnv.SSH_AUTH_SOCK` (DEVC-019) |
| Copy host `.gitconfig` | automatic on startup | never | copy / flatten it in `initializeCommand` + mount, or set identity in `postCreateCommand` (DEVC-019 lists what to strip) |
| known_hosts | not handled | not handled | pin keys in `/etc/ssh/ssh_known_hosts` (DEVC-019) |
| GPG agent forwarding | automatic when configured on the host | never | prefer SSH signing through the agent (DEVC-019) |
| `forwardPorts` / `portsAttributes` | forwards on localhost | ignored | `appPort` (published as `127.0.0.1:P:P`) (DEVC-016) |
| `waitFor` background hooks | attaches after `waitFor`, rest in background | runs all hooks synchronously | nothing — but don't assume background timing (DEVC-004) |

**Why.** The editor makes a config look complete: git identity, pushes
and ports all work in its terminal. The same container driven by the CLI
or an agent has no git identity, no agent, and no ports, and fails with
unrelated-looking errors ("Please tell me who you are", "Permission
denied (publickey)", connection refused). Maintainer on the CLI: "The
ssh-agent forwarding is part of the Dev Containers extension and not
part of the Dev Containers CLI."

**How.** Test the config the way it runs headless:

```bash
devcontainer up --workspace-folder . --remove-existing-container
devcontainer exec --workspace-folder . sh -c 'git config user.email && ssh-add -l && echo "$SSH_AUTH_SOCK"'
docker exec -u vscode "$(docker ps -q --filter label=devcontainer.local_folder="$PWD")" env | grep SSH_AUTH_SOCK
```

Each step VS Code would have done needs an explicit mount, variable or
lifecycle command. Since the editor adds its own on top, these don't
conflict.

Cite: [VS Code — sharing git credentials](https://code.visualstudio.com/remote/advancedcontainers/sharing-git-credentials),
[devcontainers/cli#441](https://github.com/devcontainers/cli/issues/441),
[CLI — no gitconfig / known_hosts / GPG handling; forwardPorts only merged (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/imageMetadata.ts#L192-L209).

**When NOT to apply.** Configs only ever opened in VS Code by a human.
Codespaces, which provides its own credential plumbing.
