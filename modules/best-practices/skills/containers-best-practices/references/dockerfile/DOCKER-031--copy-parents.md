---
type: Best-Practice Rule
title: Use `COPY --parents` to preserve source directory structure
description: Use `COPY --parents` (Dockerfile ≥1.20) to preserve source directory structure instead of flattening or post-copy `mkdir`.
tags: [filesystem]
x-bp-when: dockerfile
---

**What.** `COPY --parents <src> <dest>` (stable since Dockerfile syntax
1.20, which `docker/dockerfile:1` includes — earlier `-labs` only) keeps the source path structure
relative to the build context instead of flattening it into the
destination.

**Why.** Without `--parents`, `COPY src/pkg/*.py /app/` flattens every
matched file into `/app/`, colliding `a/x.py` and `b/x.py` and losing the
package layout. The workarounds are a `COPY` per directory or post-copy
`mkdir`/`mv` gymnastics — verbose and brittle the moment the tree changes.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
# preserves src/pkg/ under /app/
COPY --parents src/pkg/*.py /app/
```

Pairs with `--exclude` (DOCKER-028) to copy a structured subtree minus a
few files.

**When NOT to apply.** When you actually want a flat destination (copying
a handful of files into one dir) — plain `COPY` is simpler. And on
frontends older than 1.20, fall back to per-directory copies.

Cite: [Dockerfile reference — COPY --parents](https://docs.docker.com/reference/dockerfile/#copy---parents).
