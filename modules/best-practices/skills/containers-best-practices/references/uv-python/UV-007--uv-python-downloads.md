---
type: Best-Practice Rule
title: Use `UV_PROJECT_ENVIRONMENT` / `UV_PYTHON_DOWNLOADS=0` for system-Python builds
description: Set `UV_PYTHON_DOWNLOADS=0` (use the base image's Python, don't download another) and optionally `UV_PROJECT_ENVIRONMENT` pointed at the system prefix (install into system Python, skip the `.venv` indirection) for system-Python builds.
tags: [environment-variables, reproducibility]
x-bp-when: uv
---

**What.** When the base image already provides a Python you trust
(`python:3.12-slim`), tell uv to use *that* Python instead of downloading
its own, and optionally to install into the system site-packages instead
of a `.venv`:

```dockerfile
ENV UV_PYTHON_DOWNLOADS=0
ENV UV_PROJECT_ENVIRONMENT=/usr/local
```

**Why.**

- `UV_PYTHON_DOWNLOADS=0` — a fail-fast guard. When the base image's Python satisfies the project's request, uv uses it and downloads nothing, with or without this setting. When it doesn't (a `.python-version` or `requires-python` asking for a newer version than the image has), uv's default is to silently download a managed Python and build the venv against it. That interpreter lives in uv's managed-Python directory in the builder stage (`uv python dir`), so a runtime stage that copies only the venv gets a dangling `bin/python`. With `0`, the build stops with an error instead.
- `UV_PROJECT_ENVIRONMENT=/usr/local` — uv defaults to creating `.venv/` in the working directory. For minimal final stages, you may want to install directly into the system Python instead, skipping the `PATH="/app/.venv/bin:$PATH"` shim. Mostly useful when copying *into* a fresh final stage.

**⚠️ Destructive footgun.** `uv sync` removes packages from the target
environment that aren't in the lockfile — by design. Astral's docs warn:
*"uv sync will remove extraneous packages from the environment by default
and, as such, may leave the system in a broken state."* When
`UV_PROJECT_ENVIRONMENT=/usr/local`, that **includes system-installed
Python packages** the image's base layer relied on (apt-installed `pip`,
`setuptools`, distribution-managed libraries). On Debian/Ubuntu base
images with apt-installed Python packages, this *will* delete them.

Safe-ish on:

- `python:X.Y-slim` (only `pip`, `setuptools`, `wheel` in site-packages — all replaceable).
- Distroless final stages built from scratch.
- Any image where you fully control what's in the system Python's `site-packages` and don't depend on apt for Python libs.

Dangerous on:

- Stock Debian/Ubuntu base images with `apt-get install python3-*` packages.
- Anything where another tool has installed into `/usr/local` and you'd lose it.

If in doubt: stay with the default `.venv`-in-workspace approach
(UV-002). Use this pattern only when you've consciously chosen to wipe
system site-packages.

**How.** System-Python sync, no `.venv` indirection:

```dockerfile
# safe — python:slim only ships pip/setuptools/wheel in site-packages
FROM python:3.13-slim-trixie AS final
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
ENV UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/usr/local \
    UV_LINK_MODE=copy

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable --no-dev

ENTRYPOINT ["python", "-m", "myapp"]
```

Accepted values for `UV_PYTHON_DOWNLOADS`: `automatic` (default),
`manual`, `never`. `0` is accepted as a falsy alias for `never` — both
work.

The combination can help in distroless final stages where a `.venv`
adds path-shimming for no gain, but only if the builder's Python matches
the distroless one. Distroless Python lives at `/usr/bin` (and its
version follows the Debian release), while `python:*-slim` uses
`/usr/local/bin`. Packages synced into a slim builder's `/usr/local`
aren't on the distroless interpreter's path. Build in an image with the
same interpreter, or check `sys.path` in the final image.

**When NOT to apply.**

- Debian/Ubuntu/RHEL base images with apt/yum-installed Python packages — `uv sync` will delete them.
- When you specifically want uv-managed Python versions for parity with dev (Astral's uv-managed builds differ slightly from the official `python:` image — same versions, different patches). Then add `ENV UV_PYTHON_CACHE_DIR=/root/.cache/uv/python` beside the `RUN --mount=type=cache,target=/root/.cache/uv` mount: by default the downloaded archive (about 34 MB for CPython 3.12) is not cached, so every cache-miss rebuild fetches it again ([uv Docker guide](https://docs.astral.sh/uv/guides/integration/docker/#caching)).
- When you want isolation between system Python and project deps. Then prefer the default `.venv`-in-workspace approach (UV-002).
