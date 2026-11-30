---
type: Best-Practice Rule
title: "`pip install` without `--no-cache-dir` (when no cache mount)"
description: "`pip install` takes `--no-cache-dir` and uv takes `--no-cache` / `UV_NO_CACHE=1`, unless the install is wrapped in a BuildKit cache mount; the default cache bloats the layer."
tags: [image-size, caching]
x-bp-when: dockerfile
---

**What.** `RUN pip install <packages>` should pass `--no-cache-dir`
unless the install is wrapped in a BuildKit cache mount. Without the
flag, pip writes its wheel cache under `~/.cache/pip/` (typically
`/root/.cache/pip/`), and that directory persists into the resulting
layer.

**Why.** The pip wheel cache can easily reach 100–500MB for a
moderately-sized project (every wheel pip downloads, plus
already-built source distributions). It serves no purpose at runtime
— pip won't be invoked again — and just inflates the layer. This is
the most common cause of "why is my Python image 2GB" complaints.

There are two correct fixes, depending on whether you want
cross-build caching:

1. **Disable the cache entirely** — `--no-cache-dir` — when you don't need cross-build cache reuse (single-shot prod images, layer is already cached by `COPY pyproject.toml` ordering).
2. **Use a BuildKit cache mount** — `RUN --mount=type=cache,target=/root/.cache/pip` — when you *do* want cross-build cache reuse. The cache lives outside the layer, so no bloat.

Both achieve "no pip cache in the final image." Pick one.

**How.**

```dockerfile
# bad — pip cache lands in layer, +200MB for nothing
RUN pip install -r requirements.txt
```

```dockerfile
# good — option 1: no cache at all
RUN pip install --no-cache-dir -r requirements.txt
```

```dockerfile
# good — option 2: BuildKit cache mount (cross-build cache reuse, layer stays clean)
# syntax=docker/dockerfile:1
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked \
    pip install -r requirements.txt
```

Same pattern applies to other Python tools:

- `pip wheel` — `--no-cache-dir` (or cache-mount `/root/.cache/pip`)
- `pipx install` — cache-mount `/root/.cache/pip` works; `--no-cache-dir` propagates through if exported
- `poetry install` — set `POETRY_CACHE_DIR=/tmp/poetry-cache` + clean, or cache-mount it
- `uv` — wrap in `--mount=type=cache,target=/root/.cache/uv` (UV-002/UV-003), or pass `--no-cache` / set `ENV UV_NO_CACHE=1` when there is no cache mount ([uv in Docker](https://docs.astral.sh/uv/guides/integration/docker/#caching)). Without either, the cache stays in the layer: `uv pip install --system six` left 140K in `/root/.cache/uv`; with `UV_NO_CACHE=1` the directory was absent.

**When NOT to apply.** **Never** pass `--no-cache-dir` or set
`ENV PIP_NO_CACHE_DIR=1` alongside a `--mount=type=cache,target=/root/.cache/pip`
BuildKit cache mount — it silently disables the cache and leaves the mount
empty on every rebuild (UV-015). Inside a multi-stage builder stage that does
not use a cache mount, keeping `--no-cache-dir` is still worthwhile so exported
builder layers (`--cache-to mode=max`) stay small.
