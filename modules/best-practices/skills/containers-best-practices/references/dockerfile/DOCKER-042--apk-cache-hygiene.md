---
type: Best-Practice Rule
title: "Alpine `apk` cache hygiene: `--no-cache` without a mount, OR `/etc/apk/cache` symlink + `/var/cache/apk` mount"
description: "Alpine `apk` cache hygiene: use `apk add --no-cache` without a mount, OR enable Alpine's `apk` cache symlink + mount `--mount=type=cache,id=apk-${TARGETARCH:-amd64},target=/var/cache/apk,sharing=locked` without `--no-cache` or `rm -rf`."
tags: [caching, image-size]
x-bp-when: dockerfile
---

**What.** On Alpine images, pick one of two clean modes and never mix them:
- **Without a BuildKit cache mount:** `RUN apk add --no-cache <pkgs>` (never bare `apk update && apk add` leaving `/var/cache/apk/*` baked into the layer).
- **With a BuildKit cache mount:** first enable Alpine's local package cache with `RUN ln -s /var/cache/apk /etc/apk/cache`, then mount `--mount=type=cache,id=apk-${TARGETARCH:-amd64},target=/var/cache/apk,sharing=locked` and run `apk update && apk add <pkgs>` — **omit `--no-cache`** and do not `rm -rf /var/cache/apk/*`.

**Why.** Bare `apk update && apk add` commits the package index into the image
layer. On stock Alpine images (`alpine:3.23`, apk-tools 3.0.9), `/etc/apk/cache`
does not exist by default: mounting `/var/cache/apk` without creating the
symlink caches only `APKINDEX.*.tar.gz` and **zero `.apk` package files**!
Likewise, passing `--no-cache` alongside a cache mount bypasses the cache
entirely (mirroring `docker-clean` in DOCKER-018 and `PIP_NO_CACHE_DIR` in
UV-015).

**How.**

```dockerfile
# Mode A — simple / ephemeral runner (no cache mount)
RUN apk add --no-cache ca-certificates tzdata

# Mode B — fast local / persistent builder (symlink enables .apk caching; omit --no-cache)
ARG TARGETARCH
RUN ln -s /var/cache/apk /etc/apk/cache
RUN --mount=type=cache,id=apk-${TARGETARCH:-amd64},target=/var/cache/apk,sharing=locked \
    apk update && apk add ca-certificates tzdata
```

**When NOT to apply.** Non-Alpine bases (Debian/Ubuntu use DOCKER-018/019/020;
RHEL/UBI uses `dnf install --setopt=install_weak_deps=False ... && dnf clean all`
or `--mount=type=cache,target=/var/cache/dnf,sharing=locked`).
