---
type: Best-Practice Rule
title: "SSH and git credentials: forward the agent, never key files"
description: "SSH and git credentials: bind the host ssh-agent socket (the CLI never forwards it), never key files or the host SSH dir; pin known_hosts; strip credential helpers and host pagers from a copied gitconfig."
tags: [secrets, auth]
x-bp-when: devcontainer
---

**What.** Give the container the host's **ssh-agent socket**, never
private key files, the host's `~/.ssh` directory or its `~/.ssh/config`.
Verify host keys against **pinned** known_hosts entries, not trust on
first use. If a host gitconfig is copied in, strip anything that names a
host binary.

**Why.**

- **Key files are copyable; an agent is not.** A bind of the host `~/.ssh`
  (even read-only) exposes every private key to every process in the
  container — dependency install scripts, test code, a coding agent in
  auto-approve mode. With only the agent socket, those processes can sign
  while the container runs, but cannot copy the key out.
- **A host `~/.ssh/config` rarely works in the container.** Its
  `IdentityFile`, `Include`, `ControlPath` and `ProxyCommand` lines name
  host paths and host binaries, and a config that is a symlink into a
  dotfiles checkout dangles. It fails silently: ssh just ignores it.
- **The editor and the CLI differ.** VS Code forwards the host agent
  automatically when one is running (no setting), but only into processes
  it starts. The devcontainer CLI never forwards it — maintainer:
  "The ssh-agent forwarding is part of the Dev Containers extension and
  not part of the Dev Containers CLI. You could mount the ssh-agent's
  socket and then point SSH_AUTH_SOCK at it"
  ([devcontainers/cli#441](https://github.com/devcontainers/cli/issues/441)).
  `devcontainer exec`, `docker exec` and agents started that way see no
  agent unless you mount it (DEVC-024).
- **Socket-mount failure modes.** `${localEnv:SSH_AUTH_SOCK}` with the var
  unset or empty is a hard `docker run` error ("invalid value for
  'source': value is empty"). With a stale value (the agent restarted at a
  new path), the source path is missing. Docker re-resolves a bind source
  on every container *start*. A host agent at a stable path (e.g. a
  systemd user agent at `$XDG_RUNTIME_DIR/ssh-agent.socket`) therefore
  heals with a stop/start, while a per-login random path (`ssh-agent -s`
  under `/tmp/ssh-XXXX/`) needs a container recreate every time.
- **Read-only known_hosts alone breaks.** With the default
  `StrictHostKeyChecking ask`, a host missing from a read-only file fails
  non-interactively with "Host key verification failed". Switching to
  `accept-new` on a file that can never be written makes every connection
  a fresh trust-on-first-use.
- **Copied gitconfig pitfalls.** `credential.helper` values name host
  binaries (or are the blank `helper =` reset some tools write, which
  wipes the helper the editor injects). `core.pager`, `pager.*` and
  `interactive.diffFilter` (e.g. `delta`) name host binaries, so
  `git log` / `git add -p` break in the container.

**How.**

```jsonc
{
  "mounts": [
    // the host's agent, never its key files; unset on the host → /dev/null (no agent)
    "source=${localEnv:SSH_AUTH_SOCK:/dev/null},target=/ssh-agent.sock,type=bind",
    // container-owned ~/.ssh so known_hosts is writable and survives rebuilds
    "source=myrepo-ssh-${devcontainerId},target=/home/vscode/.ssh,type=volume",
    // hosts the host already trusts, read-only, as a second trust file
    "source=${localEnv:HOME}${localEnv:USERPROFILE}/.ssh/known_hosts,target=/home/vscode/.ssh/known_hosts.host,type=bind,readonly",
    // pinned keys committed to the repo (e.g. GitHub's published host keys)
    "source=${localWorkspaceFolder}/.devcontainer/ssh_known_hosts,target=/etc/ssh/ssh_known_hosts,type=bind,readonly"
  ],
  // containerEnv, not remoteEnv: docker exec / agent processes must see it (DEVC-023)
  "containerEnv": { "SSH_AUTH_SOCK": "/ssh-agent.sock" },
  "initializeCommand": ".devcontainer/initialize",
  "onCreateCommand": "sudo chown vscode:vscode /home/vscode/.ssh",
  "postCreateCommand": ".devcontainer/post-create.sh",
  "postStartCommand": ".devcontainer/post-start.sh"
}
```

`.devcontainer/ssh_known_hosts` — generate from the provider's API and
check it against the fingerprints it publishes. Refresh it when the
provider rotates keys:

```bash
# source: https://api.github.com/meta (ssh_keys) — verify against GitHub's published fingerprints
curl -fsSL https://api.github.com/meta | jq -r '.ssh_keys[] | "github.com " + .' > .devcontainer/ssh_known_hosts
ssh-keygen -lf .devcontainer/ssh_known_hosts   # ed25519 must read SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU
```

`.devcontainer/initialize` (host, POSIX) — make the bind sources exist
and fail loudly on a broken agent variable:

```sh
#!/bin/sh
set -eu
[ -d "$HOME/.ssh" ] || mkdir -m 700 "$HOME/.ssh"
[ -d "$HOME/.ssh/known_hosts" ] && { echo "$HOME/.ssh/known_hosts is a directory" >&2; exit 1; }
[ -f "$HOME/.ssh/known_hosts" ] || : > "$HOME/.ssh/known_hosts"
if [ "${SSH_AUTH_SOCK+set}" = set ]; then
  [ -n "$SSH_AUTH_SOCK" ] || { echo "SSH_AUTH_SOCK is set but empty — docker rejects an empty bind source; unset it or start an agent" >&2; exit 1; }
  [ -S "$SSH_AUTH_SOCK" ] || { echo "SSH_AUTH_SOCK=$SSH_AUTH_SOCK is not a live socket (stale agent env?)" >&2; exit 1; }
else
  echo "initialize: warning: no SSH agent on the host; ssh in the container will have no key" >&2
fi
```

`post-create.sh` (container, once) and `post-start.sh` (container, every
start) — warn, never fail:

```sh
# post-create.sh
chmod 700 ~/.ssh
if [ ! -e ~/.ssh/config ]; then   # written once; the volume keeps later hand edits
  printf 'UserKnownHostsFile ~/.ssh/known_hosts ~/.ssh/known_hosts.host\n' > ~/.ssh/config
  chmod 600 ~/.ssh/config
fi
[ -S /ssh-agent.sock ] || echo "post-create: WARNING no host SSH agent mounted" >&2

# post-start.sh
if [ -S "$SSH_AUTH_SOCK" ]; then
  rc=0; ssh-add -l >/dev/null 2>&1 || rc=$?
  case "$rc" in
    2) echo "post-start: agent socket is dead (host agent restarted) — stop and start the container" >&2 ;;
    1) echo "post-start: host agent has no keys loaded — run ssh-add on the host" >&2 ;;
  esac
fi
```

`/etc/ssh/ssh_known_hosts` is in the default `GlobalKnownHostsFile`, so
the pinned keys verify even with `StrictHostKeyChecking yes`. Test it:
`ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -T git@github.com`.

**Commit signing** works through the same agent with no host paths:
`git config gpg.format ssh` plus
`git config user.signingKey "key::ssh-ed25519 AAAA… comment"` (the
public key, `key::`-prefixed; the private half stays in the agent).

**Copying a host gitconfig in** (only if you must, e.g. for identity):
flatten it with `git config --global --includes --list` captured into a
variable (fail if git exits non-zero). Drop `credential.helper`,
`credential.*.helper`, `core.pager`, `pager.*` and
`interactive.difffilter` — git prints section and key names lowercased.
Write valueless boolean entries (a bare `section.key` line) as `true`.
Guards like "set only if unset" must read with
`git config --global --includes --get <key>`, or they miss values that
come through `include.path`.

**Platform notes.**

- **Windows:** the OpenSSH agent is the named pipe
  `\\.\pipe\openssh-ssh-agent`, which cannot be bind-mounted into a Linux
  container. Only VS Code bridges it. `SSH_AUTH_SOCK` is normally unset
  there, so the `:/dev/null` default applies.
- **Docker Desktop (Mac/Linux):** the host agent is exposed to containers
  at `/run/host-services/ssh-auth.sock`. Bind that path instead of
  `${localEnv:SSH_AUTH_SOCK}`.

Cite: [VS Code — sharing git credentials](https://code.visualstudio.com/remote/advancedcontainers/sharing-git-credentials),
[devcontainers/cli#441](https://github.com/devcontainers/cli/issues/441),
[ssh_config(5) — StrictHostKeyChecking, UserKnownHostsFile, GlobalKnownHostsFile](https://man.openbsd.org/ssh_config),
[GitHub's SSH key fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints),
[git-config — gpg.format, user.signingKey](https://git-scm.com/docs/git-config#Documentation/git-config.txt-usersigningKey),
[Docker Desktop — SSH agent forwarding](https://docs.docker.com/desktop/features/networking/networking-how-tos/),
[Win32-OpenSSH agent pipe](https://github.com/PowerShell/openssh-portable/blob/9a43b12c3d1dcb9b742d6b65e5f23d8022017a62/contrib/win32/win32compat/ssh-agent/agent.c#L50).

**When NOT to apply.** Containers that never talk to a git remote or SSH
host (CI builds that clone before the container starts). Codespaces,
which injects its own git credentials. The agent-socket rule itself has
no exception worth taking: if a container truly needs a key (a
deploy-only machine key), inject that one key as a secret for that job —
never the developer's host keys. Note that a mounted Docker socket makes
all of this moot (DEVC-025).
