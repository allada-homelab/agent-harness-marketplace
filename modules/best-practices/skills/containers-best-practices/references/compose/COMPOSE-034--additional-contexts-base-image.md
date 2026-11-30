---
type: Best-Practice Rule
title: Declare inter-service base images with `build.additional_contexts`
description: "When one service's Dockerfile builds `FROM` another service's image, declare `build.additional_contexts: {base: \"service:<name>\"}` — Compose builds in parallel and doesn't order builds by `image:` name."
tags: [build-performance, configuration]
x-bp-when: compose
---

**What.** When service B's Dockerfile builds `FROM` an image that
service A builds, declare it on B with
`additional_contexts: {base: "service:a"}` and write `FROM base`. Don't
rely on the `image:` name.

**Why.** Compose v2 builds service images in parallel with BuildKit, and
the docs say this "requires an explicit declaration". Checked on Compose
v5.6.0: without it, B's `FROM bpc8-nbase:1` failed with `failed to
resolve source metadata for docker.io/library/bpc8-nbase:1: ... not
found`, even though A builds that tag. With `additional_contexts:
{base: "service:a"}`, both images built (rc=0). The failure is the
lucky case: if an older image with that name exists locally or in a
registry, B quietly builds on the stale base.

**How.**

```yaml
services:
  base:
    image: myorg/base:dev
    build: ./base
  api:
    build:
      context: ./api
      additional_contexts:
        base: "service:base"   # api/Dockerfile: FROM base
```

The alternative is one multi-stage Dockerfile with a `target:` per
service, which shares layers without any cross-service reference.

Cite: [Build dependent images](https://docs.docker.com/compose/how-tos/dependent-images/),
[compose build — additional_contexts](https://docs.docker.com/reference/compose-file/build/#additional_contexts).

**When NOT to apply.** A base image built by a separate pipeline and
pulled by pinned tag or digest; it isn't built in this project.
