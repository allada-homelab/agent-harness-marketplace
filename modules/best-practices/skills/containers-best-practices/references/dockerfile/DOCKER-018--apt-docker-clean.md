---
type: Best-Practice Rule
title: Disable `docker-clean` before mounting an APT cache
description: Remove the `docker-clean` snippet from the image's apt.conf.d before mounting an APT cache (otherwise the cache is silently wiped after every install).
tags: [caching, build-performance]
x-bp-when: cache-mount
---

**What.** Debian/Ubuntu slim images ship
`/etc/apt/apt.conf.d/docker-clean`, which runs a `DPkg::Post-Invoke` hook
deleting `/var/cache/apt/archives/*.deb` after every `apt-get install`.
If you mount a BuildKit cache at `/var/cache/apt`, the post-install hook
wipes the cache on every build. Remove the hook before the first
cache-mounted apt step.

**Why.** This is a silent footgun: the build looks like it's using the
cache (BuildKit reports a hit, the mount is there), but the actual `.deb`
files are deleted milliseconds after they're written. Subsequent builds
re-download every package. Cache hit rate looks great in `docker history`,
package download time stays the same.

**How.**

```dockerfile
# syntax=docker/dockerfile:1

# Disable the post-install cleanup hook + enable keeping downloaded packages
RUN rm -f /etc/apt/apt.conf.d/docker-clean \
 && echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' \
      > /etc/apt/apt.conf.d/keep-cache

# Now the cache mount actually persists .deb files across builds
ARG TARGETARCH
RUN --mount=type=cache,id=apt-cache-${TARGETARCH:-amd64},target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=apt-lib-${TARGETARCH:-amd64},target=/var/lib/apt,sharing=locked \
    DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends build-essential libpq-dev
```

Note: with this pattern, *omit* the usual `rm -rf /var/lib/apt/lists/*`
inside the `RUN` — the cache mount lives outside the layer, so those
files don't bloat the final image anyway, and removing them defeats the
cache between steps.

Use the `Binary::apt::` prefix (not bare `APT::Keep-Downloaded-Packages`)
— that's the canonical scope; the unprefixed form has historical bugs
(see Debian bug #812111).

**When NOT to apply.** When you're not using a cache mount on apt
(uncommon — DOCKER-009 says you should). When the base image isn't
Debian/Ubuntu (Alpine, distroless, RHEL families don't have the hook).
