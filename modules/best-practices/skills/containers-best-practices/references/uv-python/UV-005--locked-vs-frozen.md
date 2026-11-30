---
type: Best-Practice Rule
title: Know the difference between `--locked` and `--frozen`
description: "`--locked` asserts the lockfile is up to date with `pyproject.toml`; `--frozen` skips that check. Default to `--locked` everywhere; use `--frozen` only in workspace pass-1 where members aren't yet present."
tags: [lockfile, reproducibility]
x-bp-when: uv
---

**What.** Two superficially similar flags:

| Flag | Meaning | When to use |
|---|---|---|
| `--locked` | "Assert that `uv.lock` is up to date with `pyproject.toml`. Fail if not." | Production builds, final sync, and any "this must be reproducible" context. |
| `--frozen` | "Don't even check — just use `uv.lock` as-is." | When you don't have all the inputs uv needs to verify the lock (e.g. pass-1 of a workspace install where workspace member `pyproject.toml` files aren't copied yet). |

**Why.** `--locked` is the safer default — it catches the "you edited
`pyproject.toml` but forgot to refresh `uv.lock`" mistake. `--frozen`
exists for cases where the verification *can't run* (workspaces with
intermediate-layer installs), not because you don't care.

A common mistake: using `--frozen` everywhere because it's faster. That
hides drift between manifest and lock — you can ship images built from
a stale lockfile that doesn't match the manifest.

**How.** Production build, single project:

```dockerfile
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --locked --no-install-project
```

Workspace build, intermediate layer (pass 1 only):

```dockerfile
# Pass 1: workspace members not yet copied, so --locked verification can't run.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --frozen --no-install-workspace

COPY pyproject.toml uv.lock ./
COPY packages/ ./packages/

# Pass 2: all workspace members present, so --locked verification works again.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked
```

**When NOT to apply.** Local dev where you want the lockfile updated as
part of the build (`uv sync` without either flag will refresh it).
Throwaway exploratory builds.
