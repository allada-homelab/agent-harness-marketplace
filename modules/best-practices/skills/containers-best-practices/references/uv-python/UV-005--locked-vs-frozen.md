---
type: Best-Practice Rule
title: Know the difference between `--locked` and `--frozen`
description: "`--locked` asserts the lockfile is up to date with `pyproject.toml`; `--frozen` skips that check. Default to `--locked` everywhere; use `--frozen` only where the check can't run: workspace pass-1 (members not yet present) or a dynamic-metadata deps-only layer."
tags: [lockfile, reproducibility]
x-bp-when: uv
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:09.064024Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:09.064024Z", x-bp-against: "uv 0.14.0 sync docs; uv#9379"}
sources:
  - {id: "uv-sync-docs", resource: "https://github.com/astral-sh/uv/blob/0.14.0/docs/concepts/projects/sync.md"}
  - {id: "uv-9379", resource: "https://github.com/astral-sh/uv/issues/9379"}
---

**What.** Two superficially similar flags:

| Flag | Meaning | When to use |
|---|---|---|
| `--locked` | "Assert that `uv.lock` is up to date with `pyproject.toml`. Fail if not." | Production builds, final sync, and any "this must be reproducible" context. |
| `--frozen` | "Don't even check — just use `uv.lock` as-is." | When you don't have all the inputs uv needs to verify the lock: pass-1 of a workspace install where workspace member `pyproject.toml` files aren't copied yet, or a deps-only layer with dynamic metadata (`dynamic = ["version"]`) that `--locked` would have to build the project to read ([uv#9379](https://github.com/astral-sh/uv/issues/9379)). |

**Why.** `--locked` is the safer default — it catches the "you edited
`pyproject.toml` but forgot to refresh `uv.lock`" mistake. `--frozen`
exists for cases where the verification *can't run* (workspaces with
intermediate-layer installs, dynamic-metadata deps-only layers), not
because you don't care. The full exception list, which also allows
`--frozen` after a separate `uv lock --check` gate, is in
[UVP-011](../../../uv-best-practices/references/lockfile/UVP-011--locked-vs-frozen.md).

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
