---
type: Best-Practice Rule
title: "Two-tier named volume naming: shared caches vs per-worktree state"
description: "Two-tier named volume naming: `<tool>-cache` host-wide for DEVC-005's shareable caches (`<repo>-<tool>` for any other cache), `<repo>-<purpose>-${devcontainerId}` for per-worktree state (`.venv`, history, tool auth); chown mount targets and the parent dirs Docker creates root-owned; prune orphaned per-worktree volumes by name, never `docker volume prune --all`."
tags: [volumes, caching]
x-bp-when: devcontainer
---

**What.** Split your named volumes into two tiers:

- **Shared caches** — named for the tool alone (`uv-cache`, `go-mod-cache`, `pre-commit-cache`) so every repo and worktree on the host reuses one cache. Only for the caches DEVC-005 lists as safe to share; any other cache (pnpm store, Cargo registry) keeps a `<repo>-<tool>` name.
- **Per-worktree state** — named with `<repo>-<purpose>-${devcontainerId}` so each worktree has its own isolated copy (`.venv`, tool authentication, shell history).

**Why.** Docker volume names are global per daemon. For a cache built
for concurrent use, that is the point: a shared name stores each wheel
or module once per host (DEVC-005). For state it is a collision.
Without `<repo>-` and `${devcontainerId}`, rebuilding the dev container
in one worktree can clobber another's `.venv` (and `uv sync` writes
absolute paths into console-script shebangs that point at the
*current* workspace path, so venvs are *not* shareable across
worktrees regardless).

**How.**

```jsonc
{
  "mounts": [
    // shared by every dev container on the host (DEVC-005, DEVC-031)
    "source=uv-cache,target=/home/vscode/.cache/uv,type=volume",
    "source=pre-commit-cache,target=/home/vscode/.cache/pre-commit,type=volume",
    // shared across this repo's worktrees only — not on DEVC-005's list
    "source=myrepo-pnpm-store,target=/home/vscode/.local/share/pnpm/store,type=volume",

    // per-worktree — isolated, won't contaminate siblings
    "source=myrepo-venv-${devcontainerId},target=/workspaces/${localWorkspaceFolderBasename}/.venv,type=volume",
    "source=myrepo-bash-history-${devcontainerId},target=/commandhistory,type=volume"
  ]
}
```

Pair with an `onCreateCommand` that `chown`s the mount targets to the
non-root container user. A new, empty named volume takes the content
*and ownership* of the target directory if it already exists in the
image. If the target path does not exist in the image (a `.venv` under
the workspace, `/commandhistory`), Docker creates the mountpoint
root-owned, **and any missing parent directories too**: mounting at
`~/.cache/uv` leaves `~/.cache` root-owned, and a later tool that
writes beside it fails (`PermissionError: /home/vscode/.cache/pre-commit`,
seen live 2026-11-21). Chown each mount target and its parent dirs
inside `$HOME`, non-recursively
(`sudo chown vscode:vscode /home/vscode/.cache /home/vscode/.cache/uv`).
See DEVC-007 / DEVC-010, and
[Docker — populate a volume using a container](https://docs.docker.com/engine/storage/volumes/#populate-a-volume-using-a-container).

**Per-worktree volumes outlive their worktree.** Removing a worktree
and its container leaves every `${devcontainerId}` volume behind
(venv, Claude, Codex, SSH, history). Prune them by name once no
container references them:

```bash
docker volume ls -q --filter dangling=true --filter name=myrepo- | grep -- '-venv-\|-claude-\|-codex-' | xargs -r docker volume rm
```

Never `docker volume prune --all`: it removes every named volume no
container references, and a shared cache whose containers are all
stopped is one of them.

**When NOT to apply.** Single-worktree workflows where you only ever
develop on one branch at a time can drop `${devcontainerId}`. Keep the
`<repo>-` prefix on state volumes even there, so they don't collide
with other projects.
