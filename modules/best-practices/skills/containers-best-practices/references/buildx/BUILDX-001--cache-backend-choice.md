---
type: Best-Practice Rule
title: Pick a cache backend per scenario
description: "Pick a cache backend per scenario: `gha` for GitHub Actions, `registry` for portable CI, `inline` for simplest-but-limited, `local` for single-machine. A `type=local` dir that persists between runs needs `--cache-to ...,reset=true` (Buildx ≥0.35) or it grows on every export."
tags: [caching, ci, build-performance]
x-bp-when: cache-export
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:42.298442Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:42.298442Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Buildx v0.38.0, BuildKit v0.35.2, Compose v5.6.0"}
---

**What.** BuildKit supports several `--cache-from` / `--cache-to`
backend types. The right choice depends on where the build runs:

| Backend | Best for | Driver requirement |
|---|---|---|
| `type=inline` | Image-exporter builds where you push to a registry anyway | Any; `docker` driver only with the containerd image store |
| `type=registry` | Cross-CI portability; biggest fit when you push to a registry | Any; `docker` driver only with the containerd image store |
| `type=gha` | GitHub Actions specifically — built-in cache backend with action support | Any; `docker` driver only with the containerd image store |
| `type=local` | Single-machine builds with a persistent cache dir; export with `reset=true` when the dir persists between runs | Any; `docker` driver only with the containerd image store |
| `type=s3` | AWS-native CI (experimental) | `docker-container` / `kubernetes` |
| `type=azblob` | Azure-native CI (experimental) | `docker-container` / `kubernetes` |

**Why.** External caches are "almost essential" in ephemeral CI runners
(per the [official docs](https://docs.docker.com/build/cache/backends/))
because nothing persists between runs. Picking the right backend for
your CI platform makes the difference between 30-second cache hits and
5-minute cold builds.

The **default `docker` driver** "supports the `inline`, `local`,
`registry`, and `gha` cache backends, but only if you have enabled the
containerd image store" (the default image store on Docker Engine 29+ and
Docker Desktop). With the classic image store, or for the other backends,
switch builder drivers (BUILDX-005).

The docs label `s3` and `azblob` experimental. Keep a `registry` or
`gha` `--cache-from` as a fallback in production CI that uses them.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/build/cache/backends/_index.md

> `s3`: uploads the build cache to an
> [AWS S3 bucket](https://aws.amazon.com/s3/) (experimental).

Cite: [Cache storage backends](https://docs.docker.com/build/cache/backends/).

**How.** Decision tree:

- **Building on GitHub Actions?** Use `type=gha`. Cache lives in GHA's own cache store; no extra registry plumbing.
- **Building on any other CI, pushing to a registry?** Use `type=registry`. Tag the cache image at `myrepo/myimage:buildcache` (or per-branch).
- **Inline-only is acceptable?** Use `type=inline`. Simplest, embeds cache metadata in the pushed image — but mode is fixed at `min` and it doesn't separate cache from artifact.
- **Local dev, want a persistent cache dir between builds?** Use `type=local,dest=./buildcache` and `type=local,src=./buildcache`.

**A persisted `type=local` directory grows forever.** Each export leaves
the previous export's blobs behind ("the local cache directory grows
over time"), so a directory carried between runs by `actions/cache` or
a CI volume fills the cache quota. Export with `reset=true` (Buildx
0.35.0 or later) to delete blobs no tag references:

```bash
docker buildx build \
  --cache-from type=local,src=./buildcache \
  --cache-to   type=local,dest=./buildcache,mode=max,reset=true .
```

On older Buildx, prune the directory or export to a fresh one and swap
it in. Checked live (Buildx v0.38.0, BuildKit v0.34.2): two exports to
one directory left 7 blobs without `reset=true` and 4 with it.

Cite: [Local cache backend](https://docs.docker.com/build/cache/backends/local/),
[GitHub Actions cache — local cache](https://docs.docker.com/build/ci/github-actions/cache/#local-cache).

**When NOT to apply.** Single ephemeral build with no future runs — no
cache backend needed. Air-gapped environments where registry/cloud
backends are unreachable — fall back to `type=local`.
