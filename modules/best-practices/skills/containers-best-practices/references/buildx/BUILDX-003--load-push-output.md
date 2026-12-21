---
type: Best-Practice Rule
title: Know `--load` vs `--push` vs `--output`
description: Choose `--load` (single-arch, into local daemon), `--push` (registry, multi-arch OK), or `--output type=...` (OCI archive, local dir). Without one of these, multi-arch builds run and **discard** the result.
tags: [publishing, multi-platform]
x-bp-when: ci-build
generated: {by: "process:defect-fix", at: "2026-12-21T04:34:05.041524Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:34:05.041524Z", x-bp-against: "docker/docs exporters page, main"}
sources:
  - {id: "buildx-exporters", resource: "https://docs.docker.com/build/exporters/"}
---

**What.** A `docker buildx build` invocation produces output, and you
have to tell it *where to put the result*. There are three modes,
mutually exclusive:

| Flag | What it does | When to use |
|---|---|---|
| `--load` | Loads the built image into the local Docker daemon (so `docker images` / `docker run` see it). | Local dev; single-arch unless the daemon uses the containerd image store. |
| `--push` | Pushes the built image directly to a registry without ever touching the local daemon. | CI builds, multi-arch. |
| `--output type=<exporter>,...` | The general form. Includes `--load` and `--push` as shortcuts; also supports `oci`, `tar`, `local`, `image,...`, etc. | When you want OCI archives, tarballs, or non-default exporters. |

**Why.** This is the most common "why isn't my multi-arch image working
locally" failure: `docker buildx build --platform linux/amd64,linux/arm64
--load .` **fails** with "docker exporter does not currently support
exporting manifest lists" when the daemon uses the classic image store,
which holds one architecture per image. The containerd image store
(default on Docker Engine 29+ and Docker Desktop) stores multi-platform
images, and there multi-platform `--load` works.

Cite: [Multi-platform builds — prerequisites](https://docs.docker.com/build/building/multi-platform/#prerequisites).

Default behavior with the `docker-container` driver and no output flag:
the build runs but the result is **discarded**. Nothing happens. People
miss this because the build looks successful.

**How.**

```bash
# Local dev, single-arch — load into Docker so you can `docker run` it
docker buildx build --load --tag myimage:dev .

# CI, single or multi-arch — push to registry
docker buildx build --push \
  --platform linux/amd64,linux/arm64 \
  --tag ghcr.io/myorg/myapp:v1 .

# Multi-arch locally — must use --push (registry) or --output type=oci to a tar
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  --output type=oci,dest=./multi-arch.tar \
  --tag myimage:multiarch .

# Export to a local image dir
docker buildx build --output type=local,dest=./dist .
```

If you build without specifying `--load`/`--push`/`--output` and the
build succeeds but `docker images` shows nothing — that's the discard
case. You forgot to tell buildx what to do with the result.

**When NOT to apply.** Builds that deliberately keep no output: a
validation build such as a `pull_request` build with `push: false`
([BUILDX-014](BUILDX-014--pull-request-no-push.md)), or a test build whose
result you only want in the build cache (`--output type=cacheonly`). Buildx
defaults to `cacheonly` there (and warns); with the `docker` driver the result
is loaded instead. Any build whose image you intend to use needs one of the
three modes above.
