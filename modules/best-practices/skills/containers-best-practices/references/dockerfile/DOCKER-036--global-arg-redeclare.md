---
type: Best-Practice Rule
title: Redeclare global and platform `ARG`s inside each stage that uses them
description: Redeclare global and platform `ARG`s (`ARG TARGETARCH`) inside each stage that uses them; otherwise they expand to an empty string with no error.
tags: [configuration, multi-stage]
x-bp-when: dockerfile
---

**What.** An `ARG` declared before the first `FROM`, and the predefined
platform arguments (`TARGETPLATFORM`, `TARGETOS`, `TARGETARCH`,
`BUILDPLATFORM`, …), live in the global scope. `FROM` lines can use them,
but stages don't inherit them. Add a bare `ARG NAME` (no value) inside
every stage that reads one. It then takes the global default or the
`--build-arg` value.

**Why.** Without the redeclaration the variable expands to an empty
string, with no error. A stage that ran
`echo "v=[$V] arch=[$TARGETARCH]"` under a global `ARG V=1` printed
`v=[] arch=[]`, and `docker buildx build --check` on that file reported
"Check complete, no warnings found." The result is a download URL like
`tool-linux-.tar.gz` or an empty label, found long after the build passed.
The reference says the platform arguments "are not automatically available
inside build stages or for your `RUN` commands. To expose one of these
arguments inside the build stage redefine it without value"
([Automatic platform ARGs](https://docs.docker.com/reference/dockerfile/#automatic-platform-args-in-the-global-scope),
[variable scoping](https://docs.docker.com/build/building/variables/#scoping)).

**How.**

```dockerfile
# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim AS build
# redeclare without a value: takes the global default or --build-arg
ARG PYTHON_VERSION
ARG TARGETARCH
RUN echo "python ${PYTHON_VERSION} for ${TARGETARCH}"
```

A stage built `FROM` another stage in the same file inherits the `ARG`s
that stage declared, so declaring them once in a shared base stage also
works. DOCKER-017's per-arch cache `id=` depends on this rule.

**When NOT to apply.** A global `ARG` used only in `FROM` lines needs no
redeclaration. Neither does a stage that inherits the `ARG` from a parent
stage in the same Dockerfile.
