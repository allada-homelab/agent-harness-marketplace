---
type: Best-Practice Rule
title: Copy multi-platform images between registries with `buildx imagetools create`
description: Copy or promote multi-platform images between registries with `docker buildx imagetools create --tag <dst> <src>` (whole index, all platforms + attestations), not `docker pull` + `tag` + `push`, which carries only the host platform.
tags: [publishing, multi-platform]
x-bp-when: multi-platform
---

**What.** To mirror or promote a multi-platform image to another
registry or tag, use `docker buildx imagetools create --tag <dst> <src>`.
It copies the whole image index (every platform and its attestations)
registry to registry. Don't `docker pull` + `docker tag` + `docker push`.

**Why.** `docker pull` fetches content only for the host platform. On
the containerd image store the other platforms are kept as index
metadata with no content, so a re-push cannot republish them. The second
registry ends up with a single-arch image without attestations, which
hosts of the other architectures cannot pull. Checked live (Docker 29.9.0, containerd store): `alpine:latest`
lists 16 `Platform:` entries in `imagetools inspect`. After a pull,
`docker image ls --tree` showed content only for `linux/amd64`, and 0B
for every other platform.

**How.**

```bash
docker buildx imagetools create \
  --tag registry.example.com/mirror/myapp:1.4.2 \
  ghcr.io/myorg/myapp:1.4.2

# Verify that every platform arrived
docker buildx imagetools inspect registry.example.com/mirror/myapp:1.4.2
```

In GitHub Actions, push once with `docker/build-push-action`, then run
`imagetools create` in a later step, after a login to both registries.

Cite: [Copy image between registries with GitHub Actions](https://docs.docker.com/build/ci/github-actions/copy-image-registries/),
[buildx imagetools create](https://docs.docker.com/reference/cli/docker/buildx/imagetools/create/).

**When NOT to apply.** Single-platform images with no attestations,
where pull/tag/push copies everything there is. Copies between
registries you don't have credentials for on both sides at once.
Prefer `build-push-action` with several `tags:` across registries
when you are building anyway.
