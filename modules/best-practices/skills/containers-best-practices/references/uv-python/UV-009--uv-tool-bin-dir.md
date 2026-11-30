---
type: Best-Practice Rule
title: Set `UV_TOOL_BIN_DIR=/usr/local/bin` for images that install uv tools
description: Point `UV_TOOL_BIN_DIR` at the system bin dir when installing CLI tools via `uv tool install` on bases other than uv's derived images (those already set it), so the binaries land on `PATH` instead of uv's default executable dir (`$HOME/.local/bin`).
tags: [environment-variables, packaging]
x-bp-when: uv
---

**What.** When a derived image installs CLI tools via `uv tool install`
(ruff, mypy, pre-commit, black, mkdocs, ...), set
`UV_TOOL_BIN_DIR=/usr/local/bin` (or another directory already on
`PATH`) before running the installs. Otherwise uv places the resulting
binaries in its executable directory — `$XDG_BIN_HOME`, else
`$XDG_DATA_HOME/../bin`, else `~/.local/bin` — which isn't on `PATH` in
most base images, so the tools install successfully but aren't
findable. uv's own derived images (`ghcr.io/astral-sh/uv:python3.x-*`,
`debian`, `alpine`) already set `UV_TOOL_BIN_DIR=/usr/local/bin` since
uv 0.8, so set it yourself only when you copy uv onto another base
(`python:*`, a distro image). Checked live on uv 0.13.7: the
`python3.12-trixie-slim`, `debian` and `alpine` tags print
`/usr/local/bin`; `python:3.12-slim-trixie` leaves it unset.

```dockerfile
# syntax=docker/dockerfile:1
ENV UV_TOOL_BIN_DIR=/usr/local/bin

RUN --mount=type=cache,target=/root/.cache/uv \
    uv tool install ruff && \
    uv tool install mypy && \
    uv tool install pre-commit
```

After these `RUN`s, `ruff`, `mypy`, and `pre-commit` are immediately
runnable in subsequent stages, by the entrypoint, or by `docker exec`.

**Why.** `uv tool install` is the right primitive for "install a CLI
tool in its own isolated venv" — each tool gets its own environment so
its deps don't conflict with the project's. uv tracks tool installs in
a dedicated directory (`uv tool dir`, default `~/.local/share/uv/tools`)
and symlinks the entry-point binaries into a bin directory.

The default `~/.local/bin` works on developer laptops where
the shell adds `~/.local/bin` to `PATH` automatically (or via
`uv tool update-shell`). Inside a container, three things break:

1. **`PATH` doesn't include `~/.local/bin` in most base images.** `python:slim`, `mcr.microsoft.com/devcontainers/*`, distroless — none of them have it. So `RUN uv tool install ruff` followed by `RUN ruff check .` fails with `ruff: command not found`.
2. **`HOME` varies by user.** During `RUN`, `HOME` is `/root` (root user). After `USER 10001`, `HOME` may be unset or `/`. The "where did `uv tool install` put it?" question becomes confusing.
3. **Layering across users.** If the tool was installed as root but the final stage runs as a non-root user, `~/.local/bin` for root isn't on the non-root user's `PATH` regardless.

Setting `UV_TOOL_BIN_DIR=/usr/local/bin` (or `/opt/bin`, or any
directory already on the default `PATH`) sidesteps all three: the tool
binaries land somewhere every user can find them.

Cite: [uv guide — using uv tool install in Docker](https://docs.astral.sh/uv/guides/integration/docker/),
[uv reference — UV_TOOL_BIN_DIR](https://docs.astral.sh/uv/reference/environment/#uv_tool_bin_dir),
[uv storage — executable directory](https://docs.astral.sh/uv/reference/storage/#executable-directory).

**How.** Common patterns:

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/

# Install CLI tools so they land on PATH for every subsequent stage
ENV UV_TOOL_BIN_DIR=/usr/local/bin \
    UV_TOOL_DIR=/opt/uv-tools \
    UV_PYTHON_DOWNLOADS=0

RUN --mount=type=cache,target=/root/.cache/uv \
    uv tool install --python 3.12 ruff && \
    uv tool install --python 3.12 mypy && \
    uv tool install --python 3.12 pre-commit
```

The uv guide's other form puts the default bin directory on `PATH`
instead (`uv tool dir --bin` prints it). It suits an image that runs
only as root, since `/root/.local/bin` is root's directory (see Why, 3):

```dockerfile
ENV PATH=/root/.local/bin:$PATH
RUN uv tool install cowsay
```

`UV_TOOL_DIR` (separate from `UV_TOOL_BIN_DIR`) controls where the
tool venvs themselves live — set it to a path you can `chown` to your
container user if needed, or leave it at the default.

For dev containers that share tools across worktrees, combine with a
named-volume mount so the tools survive rebuilds:

```jsonc
// devcontainer.json
{
  "image": "myorg/python-dev:latest",
  "containerEnv": {
    "UV_TOOL_BIN_DIR": "/usr/local/bin",
    "UV_TOOL_DIR":     "/opt/uv-tools"
  },
  "mounts": [
    "source=myrepo-uv-tools,target=/opt/uv-tools,type=volume"
  ]
}
```

For final-stage images that need the tools available to a non-root
user, install during the builder stage *or* `chown` the bin directory
after install:

```dockerfile
FROM python:3.13-slim-trixie AS final
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --create-home app

ENV UV_TOOL_BIN_DIR=/usr/local/bin
RUN --mount=type=cache,target=/root/.cache/uv \
    uv tool install ruff
# /usr/local/bin is already on PATH for every user; no extra wiring needed

USER 10001:10001
ENTRYPOINT ["ruff", "check"]
```

**When NOT to apply.**

- Images that don't use `uv tool install` at all — the env var has no effect.
- Images built `FROM` a uv derived tag (`ghcr.io/astral-sh/uv:python3.x-*`, `debian`, `alpine`) — the image already sets it.
- Cases where the default `~/.local/bin` is genuinely what you want, e.g. you've explicitly added that path to the image's `PATH` and want strong scoping per user. (Rare in containers, common on dev laptops.)
- Single-stage dev containers where you `uv tool install` interactively and rely on `uv tool update-shell` having been run — but for *image*-built tool installs, prefer the explicit `UV_TOOL_BIN_DIR` declaration over relying on shell rc state.
