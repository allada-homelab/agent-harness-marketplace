---
type: Best-Practice Rule
title: Reproducible image timestamps via `SOURCE_DATE_EPOCH` + `--rewrite-timestamp`
description: Make image builds bit-for-bit reproducible via `SOURCE_DATE_EPOCH` + `--output type=image,...,rewrite-timestamp=true` (BuildKit ≥0.13); a changing epoch invalidates the cache from `WORKDIR` on.
tags: [reproducibility, supply-chain]
x-bp-when: dockerfile
---

**What.** Make image builds bit-for-bit reproducible by pinning every
file's mtime to a single epoch. Set `SOURCE_DATE_EPOCH` to the commit
timestamp (or another stable value) and pass
`--output type=image,...,rewrite-timestamp=true` to `docker buildx
build` (BuildKit ≥0.13). All files in the resulting image carry the
same epoch as their mtime, and the image's own `created` timestamp is
normalized — so two builds of the same source produce two images with
the **same content digest**.

```bash
SOURCE_DATE_EPOCH=$(git log -1 --pretty=%ct) \
  docker buildx build \
    --output type=image,name=ghcr.io/myorg/myapp:${TAG},push=true,rewrite-timestamp=true \
    --provenance=mode=max \
    .
```

Cite: [Reproducible builds with GitHub Actions](https://docs.docker.com/build/ci/github-actions/reproducible-builds/),
[buildx image exporter — rewrite-timestamp](https://docs.docker.com/reference/cli/docker/buildx/build/#output).

**Why.** Without timestamp normalization, every build embeds the *wall
clock at build time* into:

- file mtimes inside the image layers,
- the image's top-level `created` annotation,
- some package managers' install records (apt's dpkg status, pip's wheel install metadata).

That means rebuilding the same commit on Tuesday and on Friday produces
**different content digests**, even though the source, lockfiles, and
base images are identical. Concrete consequences:

1. **Provenance verification gets weaker.** SLSA / cosign attestations
   bind a signature to a digest. If the digest moves on every rebuild,
   "I have a signature for digest X" doesn't help when production is
   running digest Y from the same commit.
2. **Cache reuse breaks across builders.** Two CI runners building the
   same commit produce non-identical images, so layer-level dedup at
   the registry only partially works.
3. **You can't prove a rebuild is clean.** Supply-chain attestation
   guidance (SLSA L3+) wants "rebuild from source produces the same
   artifact." Without timestamp normalization, you can't demonstrate
   that — the rebuilt image differs from the original *only* in
   timestamps, but you have no clean way to assert "these are
   equivalent."

`rewrite-timestamp=true` is the BuildKit-side fix. Pairing it with
`SOURCE_DATE_EPOCH` (the [reproducible-builds.org standard](https://reproducible-builds.org/specs/source-date-epoch/))
means every layer's file mtimes match the commit's epoch — consistent
and source-derived.

Reproducibility closes the "but was *this* the binary?" loophole that
versioned tags and digests alone can't answer.

**How.** GitHub Actions — derive the epoch from the commit and pass it
to buildx:

```yaml
- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
  with:
    fetch-depth: 0   # so git log can find the commit
- name: Set SOURCE_DATE_EPOCH
  run: echo "SOURCE_DATE_EPOCH=$(git log -1 --pretty=%ct)" >> "$GITHUB_ENV"

- uses: docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069 # v4.4.1
- uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
  with:
    context: .
    push: true
    tags: ghcr.io/myorg/myapp:${{ github.sha }}
    outputs: type=image,name=ghcr.io/myorg/myapp:${{ github.sha }},push=true,rewrite-timestamp=true
    provenance: mode=max
    sbom: true
```

Local / GitLab / any shell-based CI:

```bash
export SOURCE_DATE_EPOCH=$(git log -1 --pretty=%ct)
docker buildx build \
  --output type=image,name=ghcr.io/myorg/myapp:${CI_COMMIT_SHA},push=true,rewrite-timestamp=true \
  --provenance=mode=max \
  --sbom=true \
  .
```

To verify reproducibility — build twice, compare digests:

```bash
SOURCE_DATE_EPOCH=$(git log -1 --pretty=%ct) docker buildx build \
  --output type=image,name=test:a,push=false,rewrite-timestamp=true .
SOURCE_DATE_EPOCH=$(git log -1 --pretty=%ct) docker buildx build \
  --output type=image,name=test:b,push=false,rewrite-timestamp=true .
docker buildx imagetools inspect test:a --raw | sha256sum
docker buildx imagetools inspect test:b --raw | sha256sum
# should match
```

Caveats worth knowing:

- **Non-deterministic build steps.** If a `RUN` step calls `date`, embeds random UUIDs, or fetches "latest" from a moving URL, those still vary. `SOURCE_DATE_EPOCH` only fixes mtimes — your build itself has to be reproducible too. Most language ecosystems (`uv sync --locked`, `npm ci`, `cargo build --locked`, `go build`) are reproducible by default; trouble comes from custom scripts.
- **Some package managers ignore the epoch.** apt's `dpkg` records install timestamps from its own clock unless you patch the database after install. For most images this is acceptable noise; for strict L3 reproducibility, install all packages in a single layer and `touch -d @${SOURCE_DATE_EPOCH}` the dpkg status file at the end.
- **A commit-time epoch discards the layer cache on every commit.** BuildKit treats `SOURCE_DATE_EPOCH` as a cache input for `WORKDIR`: "Changing `SOURCE_DATE_EPOCH` between builds invalidates the cache for `WORKDIR` and all subsequent instructions" ([WORKDIR and SOURCE_DATE_EPOCH](https://docs.docker.com/build/cache/invalidation/#workdir-and-source_date_epoch)). A rebuild with the epoch moved from `1` to `2` re-ran both `WORKDIR /app` and the `RUN` after it. When cache reuse matters more than commit-dated timestamps, use a fixed value (`--build-arg SOURCE_DATE_EPOCH=0`, as the [Unix epoch example](https://docs.docker.com/build/ci/github-actions/reproducible-builds/#unix-epoch-timestamps) does).

**When NOT to apply.**

- Dev / debug images where timestamps inside the image are diagnostically useful and reproducibility doesn't matter.
- Projects with no supply-chain story to defend — adding SBOM + provenance + reproducibility together pays off when consumers actually verify. For an internal tool with three users, it's overkill.
- Frontends older than BuildKit 0.13 — `rewrite-timestamp` is unknown and silently ignored. Bump BuildKit before relying on it.
