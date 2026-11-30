---
type: Best-Practice Rule
title: Set up `--cache-from` and `--cache-to` correctly
description: "Cache reuse requires **both** `--cache-from` and `--cache-to`. Specify `--cache-from` multiple times (branch + main fallback). Use `mode=max` for multi-stage builds. Give every cache export its own location: a registry cache `ref` distinct from the pushed image, one per branch, and a `type=gha` `scope=` per image. `image-manifest=true` is the default since BuildKit v0.21."
tags: [caching, ci, build-performance]
x-bp-when: cache-export
---

**What.** Cache reuse requires both flags. `--cache-from` reads cache;
`--cache-to` writes cache. Neither is automatic. They use the same
syntax shape:

```
--cache-from type=<backend>,ref=<location>[,parameters...]
--cache-to   type=<backend>,ref=<location>[,parameters...]
```

You can specify `--cache-from` multiple times to read from several
sources (e.g. the current branch's cache + a fallback to `main`).

**Why.** People often add `--cache-to` and assume cache reuse "just
works" — but the cache only exists *after* the first build with
`--cache-to`. The next build needs `--cache-from` pointing at the same
location to consume it. Forgetting `--cache-from` means the cache is
written but never read.

The `mode=` parameter controls how much is cached:

- `mode=min` (default) — only the layers exported into the final image. Smaller cache, faster export, but lower hit rate when builds rebuild intermediate stages.
- `mode=max` — all layers, including intermediate stages discarded by multi-stage builds. Bigger cache, higher hit rate, especially for multi-stage builds with lots of `RUN` steps. Worth the extra storage.

**How.** GitHub Actions, `type=gha`:

```yaml
- uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
  with:
    context: .
    push: true
    tags: ghcr.io/myorg/myapp:${{ github.sha }}
    cache-from: type=gha
    cache-to: type=gha,mode=max
```

GitLab CI / any registry-pushing CI, `type=registry`:

```bash
docker buildx build --push \
  --tag ghcr.io/myorg/myapp:${CI_COMMIT_SHA} \
  --cache-from type=registry,ref=ghcr.io/myorg/myapp:buildcache-${CI_COMMIT_REF_SLUG} \
  --cache-from type=registry,ref=ghcr.io/myorg/myapp:buildcache-main \
  --cache-to   type=registry,ref=ghcr.io/myorg/myapp:buildcache-${CI_COMMIT_REF_SLUG},mode=max \
  .
```

Two important details from that example:

1. **Two `--cache-from` sources** — branch cache (most likely hit) with fallback to the `main` cache. First PR on a new branch still benefits from main's cache.
2. **A cache location per export** — "No location can be written to twice, without overwriting the previously cached data." So:
   - a `type=registry` cache `ref` must differ from the image you push (`myapp:buildcache`, not `myapp:latest`), or the cache export overwrites the image;
   - each branch writes its own cache (`buildcache-${BRANCH}`), or parallel CI runs on different branches overwrite each other;
   - with `type=gha`, set `scope=<image or target>` when one workflow builds more than one image. The default scope is `buildkit`, so each build overwrites the previous image's cache:

     ```yaml
     cache-from: type=gha,scope=api
     cache-to: type=gha,scope=api,mode=max
     ```

ECR and other registries that reject an image index as a cache image
need `image-manifest=true`. It is the default since BuildKit v0.21
(checked live on BuildKit v0.34.2: the cache export was an
`application/vnd.oci.image.manifest.v1+json`). Set it explicitly only
for an older BuildKit:

```bash
--cache-to type=registry,ref=...,mode=max,oci-mediatypes=true,image-manifest=true
```

Cite: [Cache backends](https://docs.docker.com/build/cache/backends/),
[GHA cache backend](https://docs.docker.com/build/cache/backends/gha/),
[Registry cache backend](https://docs.docker.com/build/cache/backends/registry/).

**When NOT to apply.** When build time is dominated by I/O or external
network (cache won't help). Cold-start CI with no prior runs (cache
empty anyway — first run pays the cost regardless).
