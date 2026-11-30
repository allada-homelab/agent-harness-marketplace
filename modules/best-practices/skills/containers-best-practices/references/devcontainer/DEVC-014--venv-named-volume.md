---
type: Best-Practice Rule
title: Mount `.venv` (and other heavy build dirs) as a named volume on macOS, and on Linux when host and container both run uv
description: "On macOS, mount `.venv` (and other heavy tool-generated dirs) as a named volume — bind-mounted Python venvs are dramatically slower through VirtioFS. On Linux too when host and container both run uv: a shared venv symlinks an interpreter missing on the other side, so each side deletes and rebuilds it."
tags: [volumes, performance]
x-bp-when: devcontainer
---

**What.** On macOS, Docker Desktop's file-sharing layer (VirtioFS / osxfs
/ gRPC-FUSE) adds substantial latency to every `stat`, `open`, and `read`
on bind-mounted paths. For Python projects this hits hardest at the
virtual environment — thousands of small files that get stat-ed on every
import, every `pytest` collection, every `uv sync`. Mount the `.venv` as
a *named volume* (per-worktree, see DEVC-013) so it lives entirely
inside the Linux VM instead of being proxied through the file-sharing
layer.

**Why.** Real numbers from real codebases: `pytest --collect-only` on a
medium Python project goes from 15 seconds (bind-mounted `.venv`) to
<1 second (named-volume `.venv`) on Apple Silicon Docker Desktop. The
same difference applies to `import` resolution, language server indexing,
and `uv sync`. The host editor doesn't need to see `.venv` files anyway —
they're tool-generated.

**How.**

```jsonc
{
  "name": "myproject-dev",
  "remoteUser": "vscode",
  "workspaceFolder": "/workspaces/myproject",
  "mounts": [
    // the .venv lives in the Linux VM, not osxfs — fast imports, fast pytest
    "source=myproject-venv-${devcontainerId},target=/workspaces/myproject/.venv,type=volume"
  ],
  "postCreateCommand": "uv sync"
}
```

Apply the same pattern to other large generated directories:
`node_modules/`, `target/` (Rust), `.gradle/caches/`, `dist/`, `build/`.

Two caveats:

1. **Ownership.** A named volume whose target doesn't exist in the image
   (the usual case for a workspace `.venv`) mounts root-owned. A target
   that exists in the image is copied into the empty volume, content and
   ownership included. Add an `onCreateCommand` to chown the root-owned
   ones to the non-root user (DEVC-010 covers the broader idempotency
   need).
2. **Per-worktree.** uv (and most tools) write absolute paths into venv
   metadata, so the venv is bound to the workspace path it was created
   for. Use `${devcontainerId}` to keep one volume per worktree.

**Linux hosts need the volume too when both sides run uv.** There is no
file-sharing overhead on Linux, but a bind-mounted `.venv` is shared
between host and container, and its `bin/python` symlinks (and
`pyvenv.cfg` `home`) the interpreter of whichever side created it — a
path that does not exist on the other side. `uv sync` then reports
"Removed virtual environment" and rebuilds it, so host and container
delete each other's venv on every alternation. A per-worktree named
volume gives the container its own `.venv`.

It does touch the host, though. To mount a volume at `.venv` inside the
bind-mounted workspace, the daemon creates the mountpoint in the host
checkout if it is missing. With a rootful daemon that directory is empty
and root-owned, so a later host `uv venv` or `uv sync` fails with
"Permission denied". Pre-create every such mountpoint as your user from
`initializeCommand`, which runs on the host before the container starts:

```jsonc
{
  "initializeCommand": "mkdir -p .venv"
}
```

**When NOT to apply.** Linux hosts where only the container ever runs uv
against the workspace (no file-sharing overhead, and no second side to
fight over the venv). Throwaway containers where the cold-sync cost of
recreating the venv each time is acceptable.
