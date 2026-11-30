---
type: Best-Practice Rule
title: Name build stages and `COPY --from` by name, not index
description: Name build stages (`FROM … AS build`) and `COPY --from=build` by name; `COPY --from=0` silently points at another stage when stages are added or reordered.
tags: [multi-stage, reproducibility]
x-bp-when: dockerfile
---

**What.** Give each stage a name (`FROM … AS build`) and refer to it by
that name (`COPY --from=build`). Don't copy from a stage by its integer
index (`COPY --from=0`).

**Why.** Unnamed stages are numbered from 0 in `FROM` order. Insert a
stage (a new `deps` or `test` stage) or reorder two, and every index
shifts: `COPY --from=0` now copies from a different stage. Nothing in the
Dockerfile changed on that line, so review doesn't catch it. Docker's
multi-stage guide recommends naming because "even if the instructions in
your Dockerfile are re-ordered later, the `COPY` doesn't break"
([Name your build stages](https://docs.docker.com/build/building/multi-stage/#name-your-build-stages)).

**How.**

```dockerfile
# bad — breaks silently when a stage is added above
FROM golang:1.25
WORKDIR /src
COPY . .
RUN CGO_ENABLED=0 go build -o /bin/app ./cmd/app
FROM scratch
COPY --from=0 /bin/app /app

# good
FROM golang:1.25 AS build
WORKDIR /src
COPY . .
RUN CGO_ENABLED=0 go build -o /bin/app ./cmd/app
FROM scratch AS final
COPY --from=build /bin/app /app
```

Find offenders with `grep -nE -- '--from=[0-9]+' Dockerfile`.

**When NOT to apply.** Never. A name costs one word per stage, and
`docker build --target` selects stages by name.
