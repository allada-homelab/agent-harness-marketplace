---
type: Best-Practice Rule
title: Share a single pinned `FROM ... AS base` stage across Python builder and runtime
description: Share a single pinned `FROM ... AS base` stage across Python builder and runtime so copied `.venv` interpreter symlinks cannot drift across versions.
tags: [multi-stage, reproducibility]
x-bp-when: uv
---

**What.** In multi-stage Python builds that copy `/app/.venv` (or `/opt/venv`)
from `builder` to `final`, declare one shared pinned base stage
(`FROM python:3.13-slim-trixie@sha256:... AS base`) and inherit both `builder`
and `final` from `base`.

**Why.** A Python virtual environment is not self-contained: `.venv/bin/python`
is an absolute symlink to the builder's interpreter (`/usr/local/bin/python3`),
and `pyvenv.cfg` records that interpreter's `home`. When `builder` and `final`
use separate `FROM python:...` lines, updating one line without the other (or
mixing `python:3.13-slim` with a distroless `/usr/bin/python3` base) produces a
copied `.venv` pointing at a missing or ABI-incompatible interpreter. Sharing
one `base` stage guarantees both stages move in lockstep (see UV-010 for
standardizing the builder's `UV_*` environment variables).

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
WORKDIR /app

FROM base AS builder
# ... install uv and build /app/.venv ...

FROM base AS final
COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv
```

**When NOT to apply.** Native C-extension builds that deliberately use the full
official image (`python:3.13-trixie`) in `builder` and `python:3.13-slim-trixie`
in `final` (DOCKER-044) — there, keep both stages on the exact same Python
minor version and Debian codename so `/usr/local/bin/python3` still matches.
