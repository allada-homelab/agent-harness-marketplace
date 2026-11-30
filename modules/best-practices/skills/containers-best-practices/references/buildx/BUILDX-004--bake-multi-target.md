---
type: Best-Practice Rule
title: Use `docker buildx bake` for multi-target / declarative builds
description: Use `docker buildx bake` for multi-target / declarative builds — replaces long CLI commands, reads `compose.yaml` directly, builds all targets in parallel.
tags: [build-performance]
x-bp-when: dockerfile
---

**What.** `bake` lets you define build targets, args, platforms, tags,
and cache config in a file (HCL, JSON, or directly from a
`compose.yaml`) and invoke them by name. Replaces long
`docker buildx build` command lines with reusable, version-controlled
build definitions.

**Why.** Three real wins over raw `docker buildx build`:

1. **No more CLI sprawl.** A typical "build multi-arch with cache and SBOM" command is 6+ flags; bake captures that once.
2. **Multi-target builds.** Build several images in one invocation (`docker buildx bake` builds *all* default targets in parallel). One source of truth for the whole image set.
3. **Compose integration.** Bake reads `compose.yaml` directly — every service with a `build:` section becomes a target. The same compose file describes both runtime and build.

**How.** `docker-bake.hcl` (the canonical name):

```hcl
# Common config for all our images
target "_common" {
  context    = "."
  platforms  = ["linux/amd64", "linux/arm64"]
  cache-from = ["type=registry,ref=ghcr.io/myorg/api:buildcache"]
  cache-to   = ["type=registry,ref=ghcr.io/myorg/api:buildcache,mode=max"]
}

target "api" {
  inherits   = ["_common"]
  dockerfile = "Dockerfile"
  target     = "final"
  tags       = ["ghcr.io/myorg/api:latest"]
}

target "worker" {
  inherits   = ["_common"]
  dockerfile = "Dockerfile.worker"
  tags       = ["ghcr.io/myorg/worker:latest"]
}

# A group lets `bake all` build everything in parallel
group "all" {
  targets = ["api", "worker"]
}

# Default group invoked by bare `docker buildx bake`
group "default" {
  targets = ["api"]
}
```

```bash
docker buildx bake               # builds default group (api)
docker buildx bake all           # builds api + worker in parallel
docker buildx bake api worker    # explicit list
docker buildx bake --push all    # push everything
```

Compose-driven bake (the same compose file as your dev stack):

```bash
docker buildx bake --file compose.yaml --push
```

Cite: [Bake introduction](https://docs.docker.com/build/bake/introduction/),
[Bake reference](https://docs.docker.com/build/bake/reference/).

**When NOT to apply.** Single-image, single-arch projects with no
cache backend — `docker buildx build .` is simpler. When the team is
unfamiliar with HCL and the CLI hasn't grown to "too many flags" yet.
