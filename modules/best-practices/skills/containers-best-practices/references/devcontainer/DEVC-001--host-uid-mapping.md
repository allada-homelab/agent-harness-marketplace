---
type: Best-Practice Rule
title: Map host UID/GID to avoid file-ownership pain on bind mounts
description: Map host UID/GID to avoid file-ownership pain on bind mounts (`updateRemoteUserUID`; it skips taken UIDs, is off on macOS, only re-owns `$HOME`, and misfires under rootless Docker).
tags: [permissions, filesystem]
x-bp-when: devcontainer
---

**What.** On Linux hosts, the container's user should have the same UID/GID
as the host user, otherwise files created in the bind-mounted workspace
appear as owned by a different UID — and edits from the host (or container)
fail with permission errors.

**Why.** A workspace bind-mounted into a container where the container user
is `root` (UID 0) ends up with files owned by root on the host after every
`pip install`, `npm install`, or generated artifact. The next host-side
`git status` or editor save fails. macOS/Windows hide this via the file
sharing layer, but Linux dev container users hit it constantly.

**How.** Host matching is done by **`updateRemoteUserUID`** (default
`true`): on Linux, when `remoteUser` or `containerUser` is set (directly or
through the image's `devcontainer.metadata` label), the tool rewrites that
user's UID/GID to the host user's before the container starts. The
official `mcr.microsoft.com/devcontainers/*` images ship a non-root user
for this — **set (or inherit) `remoteUser` and let the remap run**.

```jsonc
{
  "image": "mcr.microsoft.com/devcontainers/python:3-3.14-trixie",
  "remoteUser": "vscode"
  // updateRemoteUserUID defaults to true — no feature needed on this image
}
```

Know its four limits (devcontainers CLI source, plus Docker's UID mapping for the fourth):

1. **Skipped when the host UID is already taken** by another user in the
   image — the build logs `User with UID exists (<name>=<uid>).` and leaves
   the remote user unchanged.
2. **Off on macOS** — the CLI only runs it on Linux hosts.
3. **Only `$HOME` is re-owned** (`chown -R` of the user's home folder).
   Anything the image baked elsewhere as UID 1000 — a venv under `/opt`,
   a `/data` dir, a tool cache — stays owned by 1000 and breaks with
   `EACCES` when the host UID differs. Re-own those paths in
   `onCreateCommand`:

```jsonc
"onCreateCommand": "sudo chown -R \"$(id -u):$(id -g)\" /opt/venv /data"
```

4. **Wrong under rootless Docker or `userns-remap`.** The remap assumes
   container UID N is host UID N. That holds only on a rootful daemon
   without user-namespace remapping. Rootless Docker maps container
   UID 0 to your host UID, and container UID N≥1 to `subuid + N - 1`.
   So a remote user remapped to your host UID (say 1000) writes files as
   host UID `subuid + 999`, and your own files in the bind-mounted
   workspace show up as `root:root` inside the container. Point the
   tooling at a rootful daemon for bind-mounted workspaces. The fallback
   is to run as `root` inside the container, which rootless maps back to
   your host user.

For custom base images that don't already have a non-root user, use the
official `common-utils` feature (option keys are **`userUid` /
`userGid`**, not `uid` / `gid`) and let `updateRemoteUserUID` do the host
matching:

```jsonc
{
  "build": { "dockerfile": "Dockerfile" },
  "remoteUser": "vscode",
  "features": {
    "ghcr.io/devcontainers/features/common-utils:2": {
      "username": "vscode",
      "userUid": "automatic",
      "userGid": "automatic"
    }
  }
}
```

`"automatic"` does **not** mean "detect the host UID": for a new user it
omits `--uid`/`--gid` so `useradd` picks the next free ID, and for an
existing user it keeps the current ID. If the user already exists,
`common-utils` does not error — it `usermod`s/`groupmod`s it to any
explicit `userUid`/`userGid` you pass.

Don't pass the host UID as a build arg via `${localEnv:UID}`: `UID` is a
shell variable in bash/zsh, not an exported environment variable, so the
tool sees it as empty. If you must bake the UID (e.g. `updateRemoteUserUID`
is skipped because the UID is taken), have `initializeCommand` write
`id -u` into a file the build reads, or free the conflicting UID in the
Dockerfile.

Cite: [json_reference — updateRemoteUserUID](https://containers.dev/implementors/json_reference/#general-properties),
[CLI updateUID.Dockerfile L20, L31 (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/scripts/updateUID.Dockerfile#L20-L31),
[CLI containerFeatures.ts L425 — Linux-only gate](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/containerFeatures.ts#L425),
[common-utils main.sh — existing user / automatic](https://github.com/devcontainers/features/blob/47406487f9b4965e4f9865f20b86805b1e2d5c0f/src/common-utils/main.sh#L447-L470),
[Docker rootless — UID/GID mapping](https://docs.docker.com/engine/security/rootless/uid-gid-mapping/).

**When NOT to apply.** macOS/Windows-only dev — the host file-sharing layer
abstracts UID mapping for you (and the CLI skips the remap there anyway).
Still worth doing for portability across contributors.
