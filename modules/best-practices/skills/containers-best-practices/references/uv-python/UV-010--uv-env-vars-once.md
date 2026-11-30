---
type: Best-Practice Rule
title: Set production builder `UV_*` env vars once instead of repeating CLI flags
description: Set production builder `UV_*` env vars once (`UV_LINK_MODE=copy`, `UV_COMPILE_BYTECODE=1`, `UV_PYTHON_DOWNLOADS=0`, `UV_NO_MANAGED_PYTHON=1`, `UV_LOCKED=1`, `UV_NO_DEV=1`, `UV_NO_EDITABLE=1`, `UV_NO_INSTALL_*`) instead of repeating flags across the two-pass sync.
tags: [environment-variables, configuration]
x-bp-when: uv
x-bp-requires: uv>=0.11.20
---

**What.** Configure production `uv` behavior once at the top of the `builder`
stage via environment variables — `UV_LINK_MODE=copy`, `UV_COMPILE_BYTECODE=1`,
`UV_PYTHON_DOWNLOADS=0`, `UV_NO_MANAGED_PYTHON=1`, `UV_LOCKED=1`, `UV_NO_DEV=1`,
`UV_NO_EDITABLE=1`, and (when needed) `UV_NO_INSTALL_PROJECT` /
`UV_NO_INSTALL_WORKSPACE` (added in uv 0.11.20) — instead of repeating flags on
every `uv sync` invocation.

**Why.** Repeating `--locked`, `--no-dev`, `--no-editable`, or
`--no-install-project` across a multi-stage Dockerfile is easy to get out of
sync between pass 1 and pass 2 — one drifts and you either ship dev deps, break
non-editable venv copies, or let `uv` download a managed Python absent from the
final stage. Setting the env vars once in `builder` keeps both passes consistent.

**How.**

```dockerfile
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=0 \
    UV_NO_MANAGED_PYTHON=1 \
    UV_LOCKED=1 \
    UV_NO_DEV=1 \
    UV_NO_EDITABLE=1

RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --no-install-project
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv sync
```

*(For workspaces, omit `UV_LOCKED=1` globally and pass `--frozen --no-install-workspace` on pass 1 and `--locked` on pass 2 per UV-008.)*

**When NOT to apply.** Multi-target Dockerfiles that build both a
test/dev image (needs dev deps or editable installs) and a production image
from shared stages — there, set the env vars on the `prod-builder` stage or
keep explicit per-command flags so the test/dev stage still gets dev deps.
