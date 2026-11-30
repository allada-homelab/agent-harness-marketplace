---
type: Best-Practice Rule
title: On `pull_request`, build but don't log in or push
description: "On `pull_request`, build but don't log in or push: gate `docker/login-action` with `if: github.event_name != 'pull_request'` and set `push: ${{ github.event_name != 'pull_request' }}`."
tags: [ci, publishing, least-privilege]
x-bp-when: ci-build
---

**What.** In a workflow that runs on both `push` and `pull_request`,
gate `docker/login-action` with `if: github.event_name != 'pull_request'`
and set `push: ${{ github.event_name != 'pull_request' }}` on the build
step. Pull requests still build the image (the Dockerfile is tested),
but they need no registry secrets and publish nothing.

**Why.** Pull-request builds that log in fail on fork PRs, which get no
repository secrets. A PR build that pushes publishes an image built from
unreviewed code to your registry, and a login step puts registry
credentials in scope for that code. Docker's own workflows use this
pattern: "Pull-request builds skip signing in to Docker Hub and pushing
the image, so they don't require registry secrets, including for pull
requests from forks."

**How.**

```yaml
on:
  push:
    branches: [main]
  pull_request:

jobs:
  docker:
    runs-on: ubuntu-latest
    steps:
      - name: Log in to the registry
        if: github.event_name != 'pull_request'
        uses: docker/login-action@<sha> # vX
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - uses: docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069 # v4.4.1
      - uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
        with:
          push: ${{ github.event_name != 'pull_request' }}
          tags: ${{ steps.meta.outputs.tags }}
```

Cite: [GitHub Actions — set up your workflow](https://docs.docker.com/build/ci/github-actions/#set-up-your-github-actions-workflow),
[manage tags and labels](https://docs.docker.com/build/ci/github-actions/manage-tags-labels/).

**When NOT to apply.** Workflows that never run on `pull_request`. A
deliberate preview-image flow for same-repo PRs, pushed to a separate
repository with its own credentials and never from a fork.
