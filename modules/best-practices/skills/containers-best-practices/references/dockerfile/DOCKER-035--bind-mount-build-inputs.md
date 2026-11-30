---
type: Best-Practice Rule
title: Bind-mount build-only inputs with `RUN --mount=type=bind` instead of `COPY`
description: Bind-mount build-only inputs (`RUN --mount=type=bind`, output written outside the read-only mount) instead of `COPY`ing them into a layer and the build cache.
tags: [image-size, build-performance]
x-bp-when: dockerfile
---

**What.** When a builder stage needs source only to produce an artifact
(a compiled binary, a wheel, a bundle), mount it into the one `RUN` that
uses it with `--mount=type=bind` and write the output *outside* the mount
target, instead of `COPY`ing the source into a layer first.

**Why.** A `COPY` puts every file into a layer and into the build cache,
even files the compile never reads. A bind mount exposes the context to
that step only. Docker's cache guide: "When the instruction is done
executing, the mounted files are not persisted in the final image, or in
the build cache. Only the output of the go build command remains." The
mount is read-only by default, so a build that writes its output into the
source tree fails, or (with `rw`) loses it: writes "will be discarded after
the `RUN` instruction completes". A change to a mounted file still
invalidates the step, the same as a `COPY` would.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM golang:1.26-trixie AS build
WORKDIR /build
# source visible to this step only; output goes outside the read-only mount
RUN --mount=type=bind,target=. \
    --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 go build -o /out/app ./cmd/app

FROM gcr.io/distroless/static-debian13:nonroot AS final
COPY --from=build --link --chown=65532:65532 /out/app /app
USER 65532:65532
ENTRYPOINT ["/app"]
```

Mount individual files the same way (`source=go.mod,target=go.mod`) for a
dependency-only step; UV-002 applies this to `pyproject.toml` / `uv.lock`.
The mount reads the filtered build context, so `.dockerignore` still
applies (SEC-001).

Cite: [optimize cache — use bind mounts](https://docs.docker.com/build/cache/optimize/#use-bind-mounts),
[Dockerfile reference — RUN --mount=type=bind](https://docs.docker.com/reference/dockerfile/#run---mounttypebind).

**When NOT to apply.** Files the final image needs at runtime (templates,
static assets, an interpreted app's source) — `COPY` them. Build tools that
insist on writing next to their inputs (in-tree `target/`, `node_modules`)
need `rw` plus an explicit copy-out, or a plain `COPY`; the rule only pays
off when the input is large and the output is small.
