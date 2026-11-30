---
type: Best-Practice Rule
title: "`apt-get update` and `apt-get install` must share a `RUN`"
description: "`apt-get update` and `apt-get install` must share a single `RUN` — split layers cache the package index separately and serve stale data on rebuild."
tags: [caching, reproducibility]
x-bp-when: dockerfile
---

**What.** `apt-get update` (which refreshes the package index) and
`apt-get install` (which uses that index) must execute in the same
`RUN` instruction. Splitting them across two `RUN` lines is broken in a
specific and confusing way.

**Why.** Docker caches each `RUN` independently. If `apt-get update`
lives in its own `RUN`, the cached layer holds the package index from
whatever timestamp the layer was originally built — possibly months ago.
On a rebuild, BuildKit sees no change to that `RUN` line, reuses the
cached layer, and the *next* `RUN apt-get install` line happily installs
from an arbitrarily stale index. The bug manifests as:

- `apt-get install` fails with "Unable to locate package X" for newly-published packages.
- Adding a package to the install line installs it from the stale index, at an old version or one the mirror no longer serves.
- Builds work on one machine and fail on another, depending on whose layer cache is "fresh enough."

This is documented at length in Docker's [build best-practices guide](https://docs.docker.com/build/building/best-practices/#apt-get)
as the canonical "apt-get cache busting" problem.

Combining the two only busts the cache when the `RUN` line *changes*.
An unchanged `apt-get update && apt-get install` layer is reused as
`CACHED` just like the split form, so it never picks up security
patches on its own. For that, rebuild on a schedule with
`docker build --pull --no-cache`
([--no-cache for clean builds](https://docs.docker.com/build/building/best-practices/#use---no-cache-for-clean-builds)).

**How.**

```dockerfile
# bad — independent RUNs, update layer caches separately from install
RUN apt-get update
RUN apt-get install -y curl
```

```dockerfile
# good — single RUN; the layer is reused or busted as a unit
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*
```

The same pattern applies to `apk` (`apk update && apk add`), `dnf`
(`dnf makecache && dnf install`), and `microdnf` — though most are
better-behaved than apt because they don't cache the index file the
same way. Apt is the worst offender, but the "update + install in one
RUN" idiom is portable hygiene.

When using BuildKit cache mounts on `/var/cache/apt` and
`/var/lib/apt/lists` (DOCKER-009 + DOCKER-018), keep update and install
together inside the *same* `RUN` even though the cache lives outside
the layer — the layer-vs-cache split is orthogonal to the
update-vs-install split.

**When NOT to apply.** Never on Debian/Ubuntu. On distros where the
package manager refreshes the index implicitly per-invocation (Alpine
`apk add` without an explicit `apk update` does this since 3.3), the
rule is moot — but follows the pattern anyway for consistency.
