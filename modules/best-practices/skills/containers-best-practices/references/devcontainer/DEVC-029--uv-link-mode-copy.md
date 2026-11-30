---
type: Best-Practice Rule
title: Set `UV_LINK_MODE=copy` when the cache is its own mount; hardlinks never cross Docker mounts
description: "Set `UV_LINK_MODE=copy` when the uv cache is its own mount: hardlinks never cross Docker mounts, even two mounts of one volume; keep the venv per container instead of moving it into the cache mount."
tags: [caching, volumes, filesystem]
x-bp-when: devcontainer
---

**What.** A cache volume (DEVC-005) and the project's `.venv` (in the
workspace bind mount or its own volume, DEVC-014) are on different
mounts, and hardlinks never cross mounts. Set `UV_LINK_MODE=copy` in
`containerEnv`. Keep the venv per container. Don't move it into the
cache mount just to get hardlinks back.

**Why.** Live (2026-11-21): `ln` between two different volumes, and
between two mounts of the **same** volume, failed with "Cross-device
link". It worked only within one mount. uv docs: with the cache on
another file system, uv "cannot link files from the cache into the
environment and must fall back to slower copy operations", and without
an explicit link mode it warns on every install (UVP-033 quotes the
warning). bun and pnpm hardlink modes hit the same limit; bun falls
back to copy silently. The venv is per-container state, not cache.
Putting it inside the shared cache mount means relocating it out of the
workspace (`UV_PROJECT_ENVIRONMENT`), where editors and tools no longer
find it as `.venv`.

**How.**

```jsonc
{
  "containerEnv": {
    "UV_CACHE_DIR": "/home/vscode/.cache/uv",
    "UV_LINK_MODE": "copy"
  }
}
```

**When NOT to apply.** A venv you deliberately keep inside the cache's
own mount, accepting a `.venv` outside the workspace. A container with
no separate cache mount, where cache and venv share one filesystem.
