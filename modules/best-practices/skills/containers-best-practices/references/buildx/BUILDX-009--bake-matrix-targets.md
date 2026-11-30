---
type: Best-Practice Rule
title: Use `bake` matrix targets + composable attributes for multi-variant builds
description: Use `bake` matrix targets + composable HCL attributes for multi-variant builds.
tags: [build-performance, configuration]
x-bp-when: dockerfile
---

**What.** `docker buildx bake` (GA) matrix targets fork one target
definition into a cartesian product of variants (arch × environment ×
flavor) built in parallel, and composable HCL attributes let
`attest`/`cache-from`/`cache-to` be structured objects that inherit
cleanly instead of fragile CSV strings.

**Why.** Hand-maintaining a separate `docker buildx build ...` command per
variant drifts — someone bumps a cache ref or an attestation flag in one
and forgets the others. A matrix defines the variants once and keeps every
combination in lockstep; composable attributes stop the
`type=registry,ref=...,mode=max` string-concatenation errors.

**How.**

```hcl
# docker-bake.hcl
target "app" {
  name = "app-${tgt.arch}"
  matrix = { tgt = [{ arch = "amd64" }, { arch = "arm64" }] }
  platforms  = ["linux/${tgt.arch}"]
  cache-to   = [{ type = "registry", ref = "ghcr.io/org/cache:${tgt.arch}", mode = "max" }]
  cache-from = [{ type = "registry", ref = "ghcr.io/org/cache:${tgt.arch}" }]
}
```

```bash
docker buildx bake          # builds all matrix entries in parallel
```

**When NOT to apply.** Single-target, single-arch builds — a matrix is
overhead with nothing to vary. Extends BUILDX-004 (use bake at all); this
rule is specifically about the matrix/composable features.
