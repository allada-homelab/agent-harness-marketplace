---
type: Best-Practice Rule
title: Be deliberate about `mounts` and `workspaceFolder`
description: "Be deliberate about `mounts` and `workspaceFolder`: never mount key files or credential dirs (SSH goes through the agent, DEVC-019); set `workspaceMount` together with `workspaceFolder`, mount the repo root, and set `workspaceFolder` explicitly in Compose configs (it defaults to `/`)."
tags: [filesystem, secrets]
x-bp-when: devcontainer
---

**What.** Know the difference between:

- `workspaceMount` + `workspaceFolder` — where the repo lives inside the container.
- `mounts` — extra volumes/bind-mounts beyond the workspace.

Don't blindly mount `~/.ssh` or `~/.aws` or `~/.docker` from the host without
thinking through what's exposed.

**Why.** A bind mount of `~/.ssh` exposes every key the host user has — to
any process running in the container, including ones triggered by malicious
dev dependencies. Same for `~/.aws/credentials` (AWS keys), `~/.docker/config.json`
(registry tokens), `~/.netrc` (npm/git credentials).

**How.** Mount only what's needed, read-only when possible, and never
private key files:

```jsonc
"mounts": [
  // ssh: the host's agent socket, never ~/.ssh or a key file — see DEVC-019
  "source=${localEnv:SSH_AUTH_SOCK:/dev/null},target=/ssh-agent.sock,type=bind",

  // a single non-secret config file, read-only
  "source=${localEnv:HOME}${localEnv:USERPROFILE}/.config/myapp/config.toml,target=/home/vscode/.config/myapp/config.toml,type=bind,readonly"
]
```

For SSH, use the agent (DEVC-019): VS Code forwards it automatically when
a host agent is running; the devcontainer CLI does not, so bind the
socket yourself. There is no official "ssh-keys" feature — the official
features list has only `sshd` (an SSH *server*). The Docker socket is not
a credential mount you can scope: it is root on the host (DEVC-025).

**The workspace mount.** Three things to get right:

- `workspaceMount` "Requires `workspaceFolder` be set as well". Set the
  two together.
- Mount the repository root (where `.git` is), "so that source control
  operations work correctly inside the container". In a monorepo, point
  `workspaceFolder` at the sub-project, not the mount.
- In a Docker Compose config, set `workspaceFolder` to the target path of
  the workspace volume in the compose file. It defaults to `/`. Checked
  with CLI 0.89.0: a compose config without it reported
  `remoteWorkspaceFolder` `/`, and `devcontainer exec pwd` printed `/`.

```jsonc
{
  "dockerComposeFile": "compose.yml",   // dev service mounts ..:/workspaces/myrepo
  "service": "dev",
  "workspaceFolder": "/workspaces/myrepo/services/api"   // sub-project; .git stays at the mount root
}
```

Cite: [spec — workspaceMount, workspaceFolder](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainerjson-reference.md?plain=1#L48-L59),
[spec — workspaceFolder and workspaceMount](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainer-reference.md?plain=1#L158-L162).

**When NOT to apply.** Trusted, isolated dev container with no external
dependencies — but assume otherwise unless you've audited.
