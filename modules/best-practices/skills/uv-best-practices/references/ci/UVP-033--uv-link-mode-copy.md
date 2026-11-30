---
type: Best-Practice Rule
title: Set `UV_LINK_MODE=copy` for cross-filesystem caches
description: Set `UV_LINK_MODE=copy` for cross-filesystem caches (GitLab CI, BuildKit cache mounts, dev container cache volumes); never `symlink`.
tags: [caching, filesystem, ci]
x-bp-when: ci
---

**What.** When the uv cache directory and the project venv are on
different filesystems (or different mount points), set:

```bash
export UV_LINK_MODE=copy
```

or in CI config:

```yaml
env:
  UV_LINK_MODE: "copy"
```

**Why.** uv's default `link-mode` is `clone` (copy-on-write) on macOS
and Linux and `hardlink` on Windows — it links wheel contents from the
cache directly into the venv, which is fast and cheap on disk. Both
require the cache and venv to be on the *same* filesystem; across
filesystems uv falls back to a full copy *with a warning* (uv 0.13.5,
default mode):

```
warning: Failed to hardlink files; falling back to full copy. This may lead to degraded performance.
         If the cache and target directories are on different filesystems, hardlinking may not be supported.
         If this is intentional, set `export UV_LINK_MODE=copy` or use `--link-mode=copy` to suppress this warning.
```

The warning isn't *wrong* — performance is genuinely degraded — but
in CI it spams every install step. Two real cases where this comes up:

1. **GitLab CI.** The cache directory and the build directory are on different volumes by default. Every `uv sync` produces a wall of warnings, drowning out real errors. ([uv GitLab guide](https://docs.astral.sh/uv/guides/integration/gitlab/))
2. **Docker BuildKit cache mounts.** `RUN --mount=type=cache,target=/root/.cache/uv` puts the cache on a separate volume from the layer being written. Same issue — falls back to copy with warnings on every install.
3. **Dev container cache volumes.** A shared `uv-cache` volume and the workspace `.venv` are different mounts, and hardlinks never cross Docker mounts, not even between two mounts of the same volume. See [DEVC-029](../../../containers-best-practices/references/devcontainer/DEVC-029--uv-link-mode-copy.md) for the dev container setup.

Setting `UV_LINK_MODE=copy` makes the copy explicit, suppresses the
warning, and matches what's actually happening anyway.

**How.**

```yaml
# GitLab CI
variables:
  UV_LINK_MODE: "copy"
  UV_CACHE_DIR: ".uv-cache"

test:
  image: ghcr.io/astral-sh/uv:0.13.7-python3.12-trixie-slim
  cache:
    key:
      files: [uv.lock]
    paths: [.uv-cache]
  script:
    - uv sync --locked --dev
    - uv run pytest
    - uv cache prune --ci
```

For Dockerfile BuildKit cache mounts (`ENV UV_LINK_MODE=copy` paired
with `--mount=type=cache` and two-pass sync), see
[UV-003](../../../containers-best-practices/references/uv-python/UV-003--uv-link-mode-cache-mount.md)
and [UV-002](../../../containers-best-practices/references/uv-python/UV-002--uv-two-pass-sync.md)
in `containers-best-practices`.

**When NOT to apply.** Local development on a single filesystem (the
common case for macOS / Linux dev machines). Don't set
`UV_LINK_MODE=copy` there — clone/hardlink is faster, and the warning
won't fire.

Never pick `symlink` as the cross-filesystem fix. Symlink mode ties
every installed package to files in the cache, so clearing the cache
(`uv cache clean`) breaks all installed packages; uv's own
[`link-mode` setting docs](https://docs.astral.sh/uv/reference/settings/#link-mode)
discourage it. Use `copy`.
