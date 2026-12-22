---
type: Best-Practice Rule
title: On `pull_request`, build but don't log in or push
description: "On `pull_request`, build but don't log in or push: gate `docker/login-action` with `if: github.event_name != 'pull_request'` and set `push: ${{ github.event_name != 'pull_request' }}`."
tags: [ci, publishing, least-privilege]
x-bp-when: ci-build
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:42.857371Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:42.857371Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Buildx v0.38.0, BuildKit v0.35.2, Compose v5.6.0"}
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
pattern, and `docker/github-builder` skips login and signing when
`push` is false, so fork pull requests need no registry secrets.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/build/ci/github-actions/manage-tags-labels.md

> GitHub Builder skips registry login and signing when `push` is false, so fork pull
> requests don't need registry secrets.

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

**GitHub Builder form.** Call the reusable workflow at job level with
`push: ${{ github.event_name != 'pull_request' }}` and
`permissions: contents: read, id-token: write` (plus `packages: write`
for GHCR). The defaults `registry-login: auto` and `sign: auto` skip login
and signing when `push` is false, so the job needs no separate login gate.
Not run live: GitHub Builder runs only in GitHub Actions, and the
`permissions` block was not tested.

```yaml
jobs:
  build:
    uses: docker/github-builder/.github/workflows/build.yml@<sha> # vX
    permissions:
      contents: read
      id-token: write
      packages: write
    with:
      output: image
      push: ${{ github.event_name != 'pull_request' }}
    secrets:
      registry-auths: |
        - registry: ghcr.io
          username: ${{ github.repository_owner }}
          password: ${{ secrets.GITHUB_TOKEN }}
```

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/build/ci/github-actions/_index.md

> With `push: false`, the default
> `registry-login: auto` skips registry login and `sign: auto` skips signing.
> Pull requests from forks can build without Docker Hub secrets or a writable
> OpenID Connect token.

Cite: [GitHub Actions — set up your workflow](https://docs.docker.com/build/ci/github-actions/#set-up-your-github-actions-workflow),
[manage tags and labels](https://docs.docker.com/build/ci/github-actions/manage-tags-labels/).

**When NOT to apply.** Workflows that never run on `pull_request`. A
deliberate preview-image flow for same-repo PRs, pushed to a separate
repository with its own credentials and never from a fork.
