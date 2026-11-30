---
type: Best-Practice Rule
title: Set an absolute `WORKDIR` explicitly
description: Set an absolute `WORKDIR` (leading `/`) explicitly; never rely on `/` or the base image's directory; `WORKDIR` does not expand a tilde.
tags: [configuration]
x-bp-when: dockerfile
---

**What.** Always declare an absolute `WORKDIR` (leading `/`) before `COPY`
or `RUN` operations that expect a specific directory. Don't rely on the
default, which is `/` or whatever the base image set. Use `WORKDIR`
rather than `RUN cd … && …`.

**Why.** Running as `/` is brittle: relative paths resolve against root,
package managers may scatter files, and security policies often disallow
writing to `/`. `WORKDIR` also creates the directory if missing — `cd`
inside a `RUN` step would fail if the dir doesn't exist.

A relative `WORKDIR` resolves against the base image's working directory,
which "may change upstream without warning, resulting in a completely
different directory hierarchy for your build"
([WorkdirRelativePath](https://docs.docker.com/reference/build-checks/workdir-relative-path/)).
`WORKDIR` also does no shell expansion: `WORKDIR ~/app` creates a literal
`/~/app` (a following `RUN pwd` prints `/~/app`). Docker's guide asks for
absolute paths and for `WORKDIR` over `RUN cd … && do-something`
([WORKDIR](https://docs.docker.com/build/building/best-practices/#workdir)).

**How.**

```dockerfile
WORKDIR /app
COPY . .
RUN make build
```

The `WorkdirRelativePath` build check flags a relative `WORKDIR`
(DOCKER-029).

**When NOT to apply.** Single-stage images that genuinely do nothing but run
`/usr/local/bin/foo` and have no working-directory expectations (rare).
