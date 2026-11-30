---
type: Best-Practice Rule
title: "Two-pass sync: install dependencies first, then the project"
description: "Two-pass sync: bind-mount manifests + `uv sync --locked --no-install-project` first; then copy source + `uv sync --locked`. Dependency layer caches independently from source edits. Declare `ARG TARGETARCH` in the stage before using it in a cache `id=`."
tags: [caching, lockfile, build-performance]
x-bp-when: uv
---

**What.** Split `uv sync` into two passes so dependency installation
caches independently of source changes:

1. **Pass 1** — bind-mount `pyproject.toml` and `uv.lock`, run `uv sync --locked --no-install-project`. Installs only external dependencies.
2. **Pass 2** — copy the project source, run `uv sync --locked`. Installs the project itself (editable).

**Why.** Without this split, every source edit invalidates the
dependency-install layer and triggers a full re-resolution + reinstall.
With it, only manifest changes (`pyproject.toml`, `uv.lock`) bust the
dependency layer; source edits only re-run a tiny final-install step.
Typical rebuild time drops from 30–60 s to 1–3 s. This is the canonical
pattern from Astral's [uv-docker-example](https://github.com/astral-sh/uv-docker-example).
Reinforces DOCKER-001 (layer ordering) for the Python ecosystem.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
WORKDIR /app
# Predefined platform ARGs are global-only; without this line the cache id
# below always expands to its default (uv-amd64) on every platform.
ARG TARGETARCH

# Pass 1: external dependencies only.
# Bind-mounts (not COPY) so the manifest files don't end up in the layer.
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --locked --no-install-project --no-dev

# Pass 2: project source + editable install.
# Copy every file the build backend reads, not just the manifests:
# `readme = "README.md"` (written by `uv init`) fails the build without it.
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    uv sync --locked --no-dev

# put the venv on PATH so `python` is the project's interpreter
ENV PATH="/app/.venv/bin:$PATH"
```

Pass 2 builds the project, so it needs everything `[project]` points at:
`readme`, `license-files`, and the package source. Missing the README
fails with "failed to open file `/app/README.md`". If your `.dockerignore`
is an allowlist (`*` then `!src/` …), add those files to it too
(SEC-001).

Why `ARG TARGETARCH` inside the stage: the predefined platform ARGs
"are available in the global scope of the Dockerfile, but they aren't
automatically inherited by build stages" ([build variables](https://docs.docker.com/build/building/variables/#multi-platform-build-arguments)).
Without the declaration `${TARGETARCH:-amd64}` always takes the fallback, so
an arm64 build shares the amd64 cache slice (DOCKER-017).

Why `--mount=type=bind` for `pyproject.toml` / `uv.lock` in pass 1: the
files are needed for the install but should not be copied into the layer
(pass 2 copies them properly). Bind mounts make them visible to that
specific `RUN` and nothing else.

Don't switch pass 2 to `uv sync --only-install-project`. It is a sync,
and syncs are exact by default, so it removes what pass 1 installed.
Checked live on uv 0.13.5: pass 2 printed `+ probe==0.1.0` and
`- six==1.16.0`, and `import six` then failed. Plain `uv sync --locked`
in pass 2 is already cheap, because the dependencies are installed and
only the project is added.

**When NOT to apply.** Projects with no dependencies (trivial scripts) —
the split has no benefit. One-stage exploratory Dockerfiles where you
don't care about rebuild speed.
