---
type: Best-Practice Rule
title: Use `ARG` or an inline `RUN` prefix for build-only values, not `ENV`
description: Use `ARG` or an inline `RUN` prefix for build-only values like `DEBIAN_FRONTEND`, not `ENV`, which persists at runtime and silently overrides `--build-arg`.
tags: [environment-variables, configuration]
x-bp-when: dockerfile
---

**What.** A value only the build needs (`DEBIAN_FRONTEND=noninteractive`,
a compiler flag) goes in an `ARG` or a per-command prefix, not in `ENV`.
When an `ENV` must be overridable at build time, declare `ARG X` and
write `ENV X=${X:-default}`, not `ENV X=default`.

**Why.** Two failure modes:

1. **`ENV` leaks into runtime.** `ENV` values "persist when a container is
   run from the resulting image", and the reference names this exact case:
   "setting `ENV DEBIAN_FRONTEND=noninteractive` changes the behavior of
   `apt-get`, and may confuse users of your image"
   ([ENV](https://docs.docker.com/reference/dockerfile/#env)). The image's
   `Config.Env` carries `DEBIAN_FRONTEND=noninteractive` into every
   container and `docker exec` session.
2. **`ENV` silently beats `--build-arg`.** "Environment variables defined
   using the `ENV` instruction always override an `ARG` instruction of the
   same name"
   ([Using ARG variables](https://docs.docker.com/reference/dockerfile/#using-arg-variables)).
   With `ARG X` then `ENV X=dflt`, a build with `--build-arg X=cli` saw
   `X=[dflt]`. With `ENV X=${X:-dflt}` it saw `X=[cli]`.

**How.**

```dockerfile
# bad — DEBIAN_FRONTEND stays set in every container from this image
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends tzdata

# good — an ARG applies to every later RUN in the stage and is not in the image's Env
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends tzdata
```

```dockerfile
# an ENV that callers can override with --build-arg NODE_ENV=...
ARG NODE_ENV
ENV NODE_ENV=${NODE_ENV:-production}
```

A per-command prefix (`RUN DEBIAN_FRONTEND=noninteractive apt-get …`)
works too, but it covers only the one command it precedes. In
`A=1 cmd1 && cmd2`, `cmd2` does not see `A`, so prefix each command or use
the `ARG`.

**When NOT to apply.** Values the running container needs (`PATH`,
`PYTHONUNBUFFERED`, a runtime `NODE_ENV`) belong in `ENV`. Secrets belong
in neither (SEC-006, SEC-014).
