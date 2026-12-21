---
type: Best-Practice Rule
title: Declare OCI image labels for traceability
description: Declare OCI image labels (`org.opencontainers.image.source`, `.revision`, `.version`, `.created`, `.licenses`) for traceability; declare per-build ARGs after the last `RUN` so they don't bust its cache.
tags: [documentation, supply-chain]
x-bp-when: ci-build
generated: {by: "process:rules-sweep", at: "2026-12-21T14:08:38.161163Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:38.161163Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0; buildx v0.38.0; Compose v5.6.0"}
---

**What.** Production-bound images should declare the standard
[OCI image labels](https://github.com/opencontainers/image-spec/blob/main/annotations.md)
that link the image artifact back to its source. At minimum:

| Label | Value |
|---|---|
| `org.opencontainers.image.source` | URL of the source repository (`https://github.com/myorg/myapp`) |
| `org.opencontainers.image.revision` | Git SHA the image was built from |
| `org.opencontainers.image.version` | Semver or release tag (`1.4.2`, `v2.0.0-rc1`) |
| `org.opencontainers.image.created` | RFC 3339 build timestamp |
| `org.opencontainers.image.licenses` | SPDX expression (`Apache-2.0`, `MIT AND BSD-3-Clause`) |
| `org.opencontainers.image.title` | Short human title |
| `org.opencontainers.image.description` | One-paragraph description |

**Why.** Without these labels, an image pulled from a registry is
opaque: you can't link it to a git commit, a build pipeline, a
license, or a release notes URL. Concrete consequences:

- **Incident response.** Production hits a CVE in a 6-month-old image. Without `org.opencontainers.image.revision`, you're spelunking through CI logs trying to figure out what commit produced that tag.
- **Registry features.** GitHub Container Registry uses `org.opencontainers.image.source` to *link* the package back to the repo in the UI. Without it, the package shows as "owned by GitHub" with no repo connection.
- **SBOMs and license compliance.** Tools like `syft` and `trivy` extract these labels into the SBOM. Auditors looking for "what's running where, under what license" rely on them.
- **Renovate / Dependabot context.** Bots can read these labels to identify which image is which.

**How.** Pass build metadata as `--build-arg`s and write them into
labels. Declare the per-build `ARG`s in the final stage, after its last
`RUN` and just before the `LABEL`s. Every `RUN` after an `ARG` receives it
as an environment variable, so a new value "can cause a cache miss" for
each of them
([Impact on build caching](https://docs.docker.com/reference/dockerfile/#impact-on-build-caching)).
With `ARG GIT_SHA` above a `RUN`, a new SHA re-ran that `RUN`. With the
`ARG` below it, the `RUN` stayed `CACHED`.

```dockerfile
FROM python:3.13-slim-trixie AS final
# ... COPY and RUN steps ...

# per-build values last, so a new commit doesn't bust the RUN cache above
ARG GIT_SHA
ARG VERSION
# commit time (the SOURCE_DATE_EPOCH value), not the wall clock
ARG BUILD_DATE

LABEL org.opencontainers.image.source="https://github.com/myorg/myapp"
LABEL org.opencontainers.image.revision="${GIT_SHA}"
LABEL org.opencontainers.image.version="${VERSION}"
LABEL org.opencontainers.image.created="${BUILD_DATE}"
LABEL org.opencontainers.image.licenses="Apache-2.0"
LABEL org.opencontainers.image.title="myapp"
LABEL org.opencontainers.image.description="The myapp service — HTTP API for X"
```

```bash
docker build \
  --build-arg GIT_SHA=$(git rev-parse HEAD) \
  --build-arg VERSION=$(git describe --tags --always) \
  --build-arg BUILD_DATE=$(date -u -d "@$(git log -1 --pretty=%ct)" +%Y-%m-%dT%H:%M:%SZ) \
  -t ghcr.io/myorg/myapp:$(git describe --tags --always) .
```

Take `created` from the commit timestamp — the same value as
`SOURCE_DATE_EPOCH` (DOCKER-030) — not the wall clock: a wall-clock
`created` changes on every rebuild of the same commit, so the image
config, and therefore its digest, is never reproducible.

Without build args, `BUILDX_GIT_LABELS=full docker buildx build .` stamps
`org.opencontainers.image.revision` and `org.opencontainers.image.source`
(plus `com.docker.image.source.entrypoint`) from the local Git checkout.
`BUILDX_GIT_LABELS=1` adds only the entrypoint and revision. On a dirty
tree, the revision gets a `-dirty` suffix
([BUILDX_GIT_LABELS](https://docs.docker.com/build/building/variables/#buildx_git_labels)).

In GitHub Actions, `docker/metadata-action` populates these
automatically from the workflow context — but it sets `created` from the
time the action runs, so override that one label with the commit time:

```yaml
- name: Commit time for the created label
  run: echo "COMMIT_TIME=$(git log -1 --format=%cI)" >> "$GITHUB_ENV"
- uses: docker/metadata-action@dc802804100637a589fabce1cb79ff13a1411302 # v6.2.0
  id: meta
  with:
    images: ghcr.io/myorg/myapp
    labels: |
      org.opencontainers.image.created=${{ env.COMMIT_TIME }}
- uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
  with:
    labels: ${{ steps.meta.outputs.labels }}
```

With the `docker/github-builder` reusable workflow
(`uses: docker/github-builder/.github/workflows/build.yml@...`), set
`set-meta-labels: true` (and `set-meta-annotations: true` for OCI
annotations). Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/build/ci/github-actions/_index.md

> The `set-meta-labels` and `set-meta-annotations` switches also apply generated
> labels and annotations; both are disabled by default.

Without them the image ships without the metadata-action OCI labels this
rule requires, and nothing fails. Use `meta-labels` / `meta-annotations`
(lists of custom values) to add or override single entries
([manage tags and labels](https://docs.docker.com/build/ci/github-actions/manage-tags-labels/),
[annotations](https://docs.docker.com/build/ci/github-actions/annotations/)).
Observed in `docker/github-builder`'s `build.yml` at its current HEAD (not a
pinned commit): `set-meta-labels` and `set-meta-annotations` are boolean
inputs with `default: false`, and `meta-labels` / `meta-annotations` are
string inputs. The workflow itself was not run.

`docker/metadata-action` is the path of least resistance — it emits
all the common OCI labels from the workflow's git context without
hand-managed build args.

Cite: [reproducible builds — git commit timestamps](https://docs.docker.com/build/ci/github-actions/reproducible-builds/#git-commit-timestamps).

**When NOT to apply.** Throwaway local images, scratch tests, dev
container *base* images that no one consumes from a registry. Anything
pushed to a shared registry should carry the minimum set above.
