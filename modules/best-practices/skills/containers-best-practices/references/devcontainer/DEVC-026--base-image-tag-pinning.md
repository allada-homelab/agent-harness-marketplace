---
type: Best-Practice Rule
title: Pin dev container base images to image-major + language + OS, or a digest
description: Pin mcr dev container images to `<image-major>-<lang>-<os>` (e.g. `python:3-3.14-trixie`) or a digest; short tags float across image majors and OS releases, which breaks features.
tags: [pinning, reproducibility]
x-bp-when: devcontainer
---

**What.** The `mcr.microsoft.com/devcontainers/*` images publish compound
tags `<image-major>-<language-version>-<os>` (e.g. `python:3-3.14-trixie`,
`javascript-node:5-24-trixie`) alongside short tags (`python:3.14`,
`javascript-node:24`). Use the compound tag, or a digest, not the short
tag.

**Why.** Short tags float across **image major versions** (breaking
changes to the image's tooling and users) **and OS releases**. The python
image's 1.x releases shipped only bookworm/bullseye variants, while
2.x+ make trixie the default. The same `python:3.14`-style tag silently
moved Debian release underneath the project. Features' OS support changes
with the OS: `docker-outside-of-docker` fails its install on Debian trixie
unless `"moby": false` is set ("The 'moby' option is not supported on
debian 'trixie' …"; `moby` defaults to `true`). A floating base tag can
therefore break a container build with no change in the repo.

**How.**

```jsonc
{
  "image": "mcr.microsoft.com/devcontainers/python:3-3.14-trixie",
  "features": {
    // trixie: moby packages unavailable — required, or install.sh exits 1
    "ghcr.io/devcontainers/features/docker-outside-of-docker:1": { "moby": false }
  }
}
```

For full reproducibility pin the digest (`…:3-3.14-trixie@sha256:…`) and
let Dependabot / Renovate bump it. When you do change the OS, re-check
every feature's options against the new release.

Cite: [devcontainers/images python manifest (tag scheme)](https://github.com/devcontainers/images/blob/c04ecb19a95e23cf7a4275993cdb3119e9f97c60/src/python/manifest.json),
[python image history 1.0.0 vs 2.0.2](https://github.com/devcontainers/images/blob/c04ecb19a95e23cf7a4275993cdb3119e9f97c60/src/python/history/2.0.2.md),
[docker-outside-of-docker install.sh L210-L214 — trixie guard](https://github.com/devcontainers/features/blob/47406487f9b4965e4f9865f20b86805b1e2d5c0f/src/docker-outside-of-docker/install.sh#L210-L214),
[`moby` option default](https://github.com/devcontainers/features/blob/47406487f9b4965e4f9865f20b86805b1e2d5c0f/src/docker-outside-of-docker/devcontainer-feature.json#L4-L21).

**When NOT to apply.** Throwaway or exploratory containers where picking
up the newest OS automatically is the point. Even then, expect feature
option breakage on OS switches.
