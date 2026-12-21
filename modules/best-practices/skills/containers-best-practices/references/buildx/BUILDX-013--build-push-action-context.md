---
type: Best-Practice Rule
title: "Set `context: .` in build-push-action when earlier steps generate files"
description: "`docker/build-push-action` builds from the Git context of the triggering ref by default and ignores files that earlier steps generated. Set `context: .` after checkout when the build needs them."
tags: [ci, reproducibility]
x-bp-when: ci-build
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:42.726330Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:42.726330Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Buildx v0.38.0, BuildKit v0.35.2, Compose v5.6.0"}
---

**What.** Without a `context` input, `docker/build-push-action` builds
from the **Git context** of the ref that triggered the workflow:
BuildKit fetches the repository at that ref itself. Files that earlier
steps generated or changed (codegen, version stamping, downloaded
artifacts, a built frontend) are ignored. When the build needs them,
check out the repository and set `context: .`.

**Why.** The build succeeds, and the image
silently ships stale or missing generated files. The action's source
falls back to the Git context when `context` is empty
(`src/context.ts`: `context: ... || defaultContext`, with
`defaultContext = new Build().gitContext()`).

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/build/ci/github-actions/_index.md

> BuildKit fetches the repository
> at the triggering Git reference. No checkout step is needed, and changes made
> by earlier steps aren't included. Use a checkout and a path context when the
> build needs files changed by earlier steps.

`docker/github-builder` also builds from the repository at the triggering
ref, and files changed in a caller job aren't included. Its `context`
input is a subdirectory of the Git tree, not a workspace path, so a build
that needs generated files must commit them or use the individual actions
with `context: .`. Not run live: GitHub Builder runs only in GitHub
Actions; this rests on its docs and workflow source.

**How.**

```yaml
steps:
  - uses: actions/checkout@<sha> # vX
  - run: make generate            # writes files the Dockerfile COPYs
  - uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
    with:
      context: .                  # build from the workspace, not from Git
      push: ${{ github.event_name != 'pull_request' }}
      tags: ${{ steps.meta.outputs.tags }}
```

Cite: [GitHub Actions — set up your workflow](https://docs.docker.com/build/ci/github-actions/#set-up-your-github-actions-workflow).

**When NOT to apply.** Builds that use only committed files. There the
Git context is the better default: it needs no checkout step and builds
exactly the committed tree.
