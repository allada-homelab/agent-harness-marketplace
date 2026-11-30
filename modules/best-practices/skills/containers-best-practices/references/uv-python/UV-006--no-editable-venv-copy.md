---
type: Best-Practice Rule
title: "`--no-editable` + copy `/app/.venv` for a minimal final stage"
description: "For minimal final images, use the copy-from-builder pattern: install with `--no-editable` in a builder stage, then `COPY --from=builder /app/.venv /app/.venv` into a clean final stage — source doesn't ship. Single stage: mount uv per `RUN` (`--mount=from=ghcr.io/astral-sh/uv:…,source=/uv,target=/bin/uv`) so the binary never ships."
tags: [multi-stage, image-size]
x-bp-when: uv
---

**What.** For production images where you want to ship the smallest
possible runtime, use the "copy-from-builder" pattern: install in a
fat builder stage with `--no-editable`, then copy *only* `/app/.venv`
(not the source) into a clean final stage.

**Why.** `uv sync` defaults to *editable* installs of the project — the
venv contains links back to the source tree at `/app/src/`. That means
the source has to ship in the final image, even though only the venv is
needed at runtime. `--no-editable` makes uv install the project as a
regular wheel into the venv, after which the source is no longer
referenced — you can copy the venv alone into a minimal final stage.

**How.** Multi-stage with copy-from-builder:

```dockerfile
# syntax=docker/dockerfile:1
# One pinned base for both stages: the venv's interpreter must exist at the
# same path, same version, in the final stage.
FROM python:3.13-slim-trixie@sha256:... AS base

FROM base AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=0
WORKDIR /app

# Pass 1: deps only
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --locked --no-install-project --no-editable --no-dev

# Pass 2: project, non-editable so we don't need source at runtime.
# README.md (and any license file) too: the build backend reads them (UV-002).
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable --no-dev

# Final stage: just the venv. No uv, no compiler, no source.
FROM base AS final
WORKDIR /app

# Non-root user with explicit numeric UID:GID (DOCKER-005, DOCKER-040)
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"
USER 10001:10001

ENTRYPOINT ["python", "-m", "myapp"]
```

Final-stage size: typically 80–120 MB (python:slim + venv), vs 300–500 MB
for the all-in-one form. No build toolchain, no source tree, no uv.

Why both stages build `FROM base`: a venv is not self-contained. Its
`bin/python` is an absolute symlink to the builder's interpreter
(`/usr/local/bin/python3` on `python:*-slim`), and `pyvenv.cfg` records
that `home`. Two separately pinned `FROM python…` lines drift apart on the
next bump, and the copied venv then points at a missing or different
Python. A shared stage keeps one pin for both.

If you keep a single stage and uv is not needed at runtime, mount the
binary into each `RUN` instead of `COPY`ing it, so uv never lands in the
image (pin it per UV-001):

```dockerfile
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.7@sha256:...,source=/uv,target=/bin/uv \
    uv sync --locked --no-dev
```

Checked live on uv 0.13.7: `uv --version` ran inside the `RUN`, and a
later `test -e /bin/uv` failed. Cite:
[uv Docker guide — using uv temporarily](https://docs.astral.sh/uv/guides/integration/docker/#using-uv-temporarily).

**When NOT to apply.** Dev containers — you *want* the source to be
editable and the env to reflect it. Single-stage images where you've
decided the size hit is acceptable for simplicity.
