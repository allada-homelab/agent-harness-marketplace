---
type: Best-Practice Rule
title: Set `UV_LINK_MODE=copy` when using a BuildKit cache mount
description: Set `ENV UV_LINK_MODE=copy` whenever a BuildKit cache mount is used — silences the cross-filesystem link warning (the default is `clone` on macOS/Linux, `hardlink` on Windows) that fires on every install otherwise.
tags: [caching, filesystem]
x-bp-when: uv
---

**What.** When the uv cache and the install target (`.venv`) live on
different filesystems — which they do when the cache is a mount and
the venv is in the image's layer FS — set `UV_LINK_MODE=copy` to silence
warnings and avoid cross-filesystem hard-link attempts.

**Why.** uv links files from the cache into the venv to save space: the
default is `clone` (copy-on-write) on macOS and Linux and `hardlink` on
Windows, and since uv 0.10.5 a failed reflink falls back to a hard link
before copying. Neither crosses filesystems, so when the cache is
mounted from a tmpfs/overlay (BuildKit cache mount) and the venv is on
the image's writable layer, uv falls back to copy *and* prints a warning
on every install. The warning is noisy in CI logs; setting the env var
explicitly avoids it and makes the behavior intentional.

**How.**

```dockerfile
ENV UV_LINK_MODE=copy

RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv sync --locked --no-dev
```

The official guide says: "Changing the `UV_LINK_MODE` silences warnings
about not being able to link files since the cache and sync target are
on separate file systems."

Other valid values: `clone` (default on macOS/Linux; copy-on-write),
`hardlink` (default on Windows; same filesystem only), `symlink` (rare,
breaks when the cache is cleaned). `copy` is the safe choice for
container builds. Source: [`link-mode` setting](https://docs.astral.sh/uv/reference/settings/#link-mode),
[uv 0.10.5 changelog](https://github.com/astral-sh/uv/blob/main/changelogs/0.10.x.md).

**When NOT to apply.** When the venv sits inside the same mount as the
cache (rare in containers). A venv in a *separate* volume does not
count, even on the same disk: hardlinks never cross Docker mounts
(DEVC-029).
