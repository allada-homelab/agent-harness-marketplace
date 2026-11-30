---
type: Best-Practice Rule
title: "Set `context: .` in build-push-action when earlier steps generate files"
description: "`docker/build-push-action` builds from the Git context of the triggering ref by default and ignores files that earlier steps generated. Set `context: .` after checkout when the build needs them."
tags: [ci, reproducibility]
x-bp-when: ci-build
---

**What.** Without a `context` input, `docker/build-push-action` builds
from the **Git context** of the ref that triggered the workflow:
BuildKit fetches the repository at that ref itself. Files that earlier
steps generated or changed (codegen, version stamping, downloaded
artifacts, a built frontend) are ignored. When the build needs them,
check out the repository and set `context: .`.

**Why.** "Changes to files made by earlier workflow steps are ignored
because the build uses files from Git." The build succeeds, and the image
silently ships stale or missing generated files. The action's source
falls back to the Git context when `context` is empty
(`src/context.ts`: `context: ... || defaultContext`, with
`defaultContext = new Build().gitContext()`).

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
