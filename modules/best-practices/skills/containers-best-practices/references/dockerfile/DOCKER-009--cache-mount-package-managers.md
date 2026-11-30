---
type: Best-Practice Rule
title: Use `RUN --mount=type=cache` for package managers (BuildKit)
description: Use `RUN --mount=type=cache` for package managers under BuildKit; it must be optional for correctness, and a non-root step needs `uid=`/`gid=` on the mount.
tags: [caching, build-performance]
x-bp-when: cache-mount
---

**What.** BuildKit provides cache mounts that persist across builds without
becoming part of the image. Mount one at the package manager's cache
directory to make repeat installs fast.

**Why.** Without a cache mount, every time a manifest changes, the package
manager re-downloads every package. With a cache mount, only the diff is
fetched — typical speedup is 5–20× for repos with many dependencies.

**How.**

```dockerfile
# syntax=docker/dockerfile:1

# uv (Python) — the full two-pass pattern is UV-002
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project --no-dev

# pip (Python)
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

# npm
RUN --mount=type=cache,target=/root/.npm \
    npm ci --prefer-offline --no-audit

# apt (remove docker-clean first per DOCKER-018; use sharing=locked; omit `rm -rf /var/lib/apt/lists/*`)
RUN rm -f /etc/apt/apt.conf.d/docker-clean \
 && echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl
```

Requires BuildKit (SEC-002) and the `# syntax=` directive at the top of the file.

A cache mount is for speed only, never for correctness. The reference:
"Your build should work with any contents of the cache directory as
another build may overwrite the files or GC may clean it if more storage
space is needed"
([RUN --mount=type=cache](https://docs.docker.com/reference/dockerfile/#run---mounttypecache)).
Never leave a build output in a cache mount for a later step to pick up.

A new cache directory is owned by `uid` 0 and `gid` 0, with mode `0755`.
A `RUN` after a non-root `USER` (DOCKER-005) cannot write to it, and the
step fails (`touch: /c/x: Permission denied`). Give the mount the step's
IDs:

```dockerfile
USER 10001:10001
RUN --mount=type=cache,target=/cache/uv,uid=10001,gid=10001 \
    UV_CACHE_DIR=/cache/uv uv sync --locked --no-install-project --no-dev
```

**When NOT to apply.** When builds happen on a fresh CI runner with no cache
persistence — the cache mount won't help and the syntax overhead isn't worth
it. Cache mounts live in the builder's local storage; `--cache-to` and
`--cache-from` do not export or restore them
([RUN --mount=type=cache](https://docs.docker.com/reference/dockerfile/#run---mounttypecache)),
so on a fresh runner every build starts with an empty mount. A second
builder that imported a `mode=max` cache marked the writing step `CACHED`
and still saw an empty mount. On GitHub Actions, persist them with
`actions/cache` plus `reproducible-containers/buildkit-cache-dance`
(pinned by SHA) ([Cache mounts](https://docs.docker.com/build/ci/github-actions/cache/#cache-mounts)),
or use a persistent builder.
