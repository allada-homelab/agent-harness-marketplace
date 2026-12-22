---
type: Best-Practice Rule
title: "`--sbom=true --provenance=mode=max` + registry-compatibility caveats"
description: The buildx CLI attaches min-mode provenance by default, which already makes the push an index. `build-push-action` uses `mode=max` (it records build-arg values) in public repos. A registry that can't store an index needs `--provenance=false` / `BUILDX_NO_DEFAULT_ATTESTATIONS=1`, not `mode=min`. One that rejects OCI-artifact attestations (BuildKit ≥0.32) needs `oci-artifact=false`. On the classic image store, attestations fail with the `docker` driver and on `--load`. SBOMs are opt-in, and they scan only the final stage unless a stage declares `ARG BUILDKIT_SBOM_SCAN_STAGE=true`.
tags: [supply-chain, publishing]
x-bp-when: attestations
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:42.584892Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:42.584892Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Buildx v0.38.0, BuildKit v0.35.2, Compose v5.6.0"}
---

**What.** `docker buildx build --sbom=true --provenance=mode=max` emits
an OCI image **with attestations**: a separate manifest for the SBOM
(Software Bill of Materials) and another for SLSA build provenance.
The result is an OCI manifest *index* that points at the image
manifest plus the two attestation manifests.

The image exporter's documented default is Docker media types
(`oci-mediatypes` defaults to `false`,
[image exporter](https://docs.docker.com/build/exporters/image-registry/)),
but an index carrying attestations must use OCI media types: BuildKit
switches to them when attestations are attached and rejects an explicit
`oci-mediatypes=false` ("cannot export attestations with
\"oci-mediatypes=false\"", `exporter/containerimage/writer.go` in
[moby/buildkit](https://github.com/moby/buildkit)). `image-manifest` is
not an image-output option at all: Docker documents it only for cache
exports (`--cache-to`), where it has defaulted to `true` since BuildKit
v0.21 ([cache storage backends](https://docs.docker.com/build/cache/backends/)).
So on a current toolchain pushing to a modern registry this round-trips
without extra flags. The catch:
some *older* registries don't accept OCI manifest indexes pointing
at non-image artifacts. ECR (pre-2024), older Harbor versions, and a
handful of internal/self-hosted registries fail the push or fail
subsequent pulls because they expect a manifest list to point at
*platform-image* manifests, not arbitrary attestation manifests.

**Why.** This is the most common "I followed the supply-chain
hardening guide and now my registry is broken" failure. The build
itself succeeds; the push either fails with a cryptic media-type error
or succeeds but subsequent `docker pull` fails with "manifest unknown"
or "unsupported media type." It's misdiagnosed as a build problem when
it's actually a registry-compatibility problem.

Note that *every* `buildx build` that pushes already carries an
attestation: the buildx CLI adds a **min-mode provenance attestation by
default**, and it is stored the same way — as an extra manifest in an
image **index**, even for a single-platform image. So `mode=min` is not a
compatibility fallback; only turning attestations off avoids the index.
SBOMs are never added by default; they need `--sbom=true` (`sbom: true`
in `docker/build-push-action`).

**Attestations need an image index, which the classic image store
cannot hold.** With the default `docker` driver on a daemon that still
uses the classic store, an attested build fails (documented; not
reproduced live, as the checked host used the containerd store), and
`--load` of an attested image needs the containerd store on any driver.
Push from a `docker-container`, `kubernetes` or `remote` builder, turn
on the containerd image store, or opt out with
`--provenance=false --sbom=false`.

The registry problem has three fixes, depending on what your registry
supports:

1. **Set OCI media types explicitly.**
   Modern OCI-compliant registries (ghcr.io, Docker Hub, GitLab,
   Quay, Artifactory ≥7.50, Harbor ≥2.10, ECR as of late 2024) accept
   this and round-trip attestations correctly:

   ```bash
   docker buildx build \
     --sbom=true --provenance=mode=max \
     --output type=image,name=ghcr.io/myorg/myapp:${TAG},push=true,oci-mediatypes=true \
     .
   ```

2. **Store attestations as plain manifests, not OCI artifacts.**
   Since BuildKit v0.32.0, attestations are stored as OCI artifacts
   when OCI media types are on: the attestation manifest gets an
   `artifactType` (`application/vnd.docker.attestation.manifest.v1+json`),
   an empty config and a `subject`. A registry or scanner that rejects
   OCI artifact manifests needs the older form. Set `oci-artifact=false`
   on the exporter, or `BUILDX_NO_DEFAULT_OCI_ARTIFACT=1` in the
   environment, before you turn attestations off:

   ```bash
   docker buildx build \
     --sbom=true --provenance=mode=max \
     --output type=image,name=registry.example.com/myapp:${TAG},push=true,oci-mediatypes=true,oci-artifact=false \
     .
   ```

   Checked live (Buildx v0.38.0, BuildKit v0.34.2, `type=oci` exporter):
   the default attestation manifest had that `artifactType`;
   `oci-artifact=false` or `BUILDX_NO_DEFAULT_OCI_ARTIFACT=1` removed it.

3. **Turn attestations off for that registry.** `--provenance=false`
   (and no `--sbom`), or `BUILDX_NO_DEFAULT_ATTESTATIONS=1` in the
   environment, pushes a plain image manifest with no index. Sign the
   image out-of-band with cosign (SEC-022) if you still need a
   supply-chain record:

   ```bash
   docker buildx build \
     --provenance=false \
     --output type=image,name=oldregistry.example.com/myapp:${TAG},push=true \
     .
   ```

**`mode=max` records build-arg values.** Max-mode provenance includes
the values of every build argument, and build arguments are visible in
image history too — never pass a secret as `--build-arg` (SEC-006,
SEC-014), least of all under `mode=max`. `docker/build-push-action`
(v4+) adds provenance by default with a different level than the CLI:
**`mode=max` for a public repository** and `mode=min` for a private
one, so a public repo publishes its build-arg values with no flag set.
A private repo must set `provenance: mode=max` for the fuller record.
`docker/github-builder` uses the same levels (max for public repos, min
for private; both SLSA v1) but exposes no `provenance` input, so a public
repo cannot lower it and a private repo cannot raise it; use the
individual actions to change the level. Set `sbom: true` for an SBOM. Not
run live: GitHub Builder runs only in GitHub Actions; this rests on its
docs and workflow source.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/build/ci/github-actions/attestations.md

> It uses max-level provenance for public repositories
> and min-level provenance for private repositories. These levels aren't caller
> inputs. Use individual actions below if you need to override the provenance
> level for a private repository.

The action adds no attestations with `load: true`, the `docker`
exporter, or `BUILDX_NO_DEFAULT_ATTESTATIONS` set.

**Provenance defaults to the SLSA v1 schema.** The `predicateType` is
`https://slsa.dev/provenance/v1` (data under `buildDefinition` and
`runDetails.metadata`); it used to be v0.2. Policies, `jq` filters or
`imagetools inspect --format` templates keyed on the v0.2 `predicateType`
or `.Provenance.SLSA.metadata` must move to the v1 layout, or pin
`--provenance=mode=max,version=v0.2` for consumers that require it. A
reviewer can grep for `provenance/v0.2`. The docs name no release for the
flip. Observed on Docker Engine 29.9.0 / Buildx v0.38.0 / BuildKit v0.35.2:
`--provenance=mode=min` wrote `predicateType`
`https://slsa.dev/provenance/v1`, and `mode=min,version=v0.2` wrote
`https://slsa.dev/provenance/v0.2`.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/build/metadata/attestations/slsa-provenance.md

> Provenance attestations default to the
> [SLSA provenance schema, version 1](https://slsa.dev/spec/v1.1/provenance#schema).
> Use [the `version` parameter](#version) to request the older v0.2 schema for
> tools that require it.

**The SBOM scans only the final stage.** Build-time dependencies in
earlier stages (or a `FROM scratch` final stage) are missing from it.
Declare `ARG BUILDKIT_SBOM_SCAN_STAGE=true` in each stage to scan (and
`ARG BUILDKIT_SBOM_SCAN_CONTEXT=true` for the build context). Passing
either only as `--build-arg`, without the `ARG`, has no effect:

```dockerfile
FROM alpine AS build
ARG BUILDKIT_SBOM_SCAN_STAGE=true
RUN apk add --no-cache build-base && make

FROM scratch
COPY --from=build /out/app /app
```

Checked live (Buildx v0.38.0, `--sbom=true` to a local output): with
no `ARG` and with `--build-arg` only, only `sbom.spdx.json` was written;
with the `ARG` declared, `sbom-build.spdx.json` for the build stage was
written too.

Cite: [Build attestations](https://docs.docker.com/build/metadata/attestations/),
[driver and image store support](https://docs.docker.com/build/metadata/attestations/#driver-and-image-store-support),
[attestations as OCI artifacts](https://docs.docker.com/build/metadata/attestations/#attestations-as-oci-artifacts),
[SBOM — scan stages](https://docs.docker.com/build/metadata/attestations/sbom/#scan-stages),
[SLSA provenance — max](https://docs.docker.com/build/metadata/attestations/slsa-provenance/#max),
[attestations with GitHub Actions](https://docs.docker.com/build/ci/github-actions/attestations/),
[attestations with GitHub Builder](https://docs.docker.com/build/ci/github-actions/attestations/#add-attestations-with-builder),
[build variables — BUILDX_NO_DEFAULT_ATTESTATIONS](https://docs.docker.com/build/building/variables/#buildx_no_default_attestations),
[BUILDX_NO_DEFAULT_OCI_ARTIFACT](https://docs.docker.com/build/building/variables/#buildx_no_default_oci_artifact).

**How.** Decision: do you control the registry?

- **ghcr.io / Docker Hub / Quay / GitLab Container Registry / modern Harbor / modern ECR** → `mode=max` + `oci-mediatypes=true` and you get full attestations.
- **Older Harbor (<2.10), ECR before late 2024, custom in-house registries you don't control** → push with `--provenance=false` (or `BUILDX_NO_DEFAULT_ATTESTATIONS=1`) and check the registry round-trips it; upgrade the registry before you upgrade attestations.
- **Unsure** → push to a staging tag first, then `docker buildx imagetools inspect <ref>` to see whether the attestation manifests survived the push:

  ```bash
  docker buildx imagetools inspect ghcr.io/myorg/myapp:${TAG} --raw \
    | jq '.manifests[] | {mediaType, digest, arch: .platform.architecture, type: .annotations."vnd.docker.reference.type"}'
  ```

  You should see one entry per platform plus, for each, an entry with
  `type: "attestation-manifest"` (platform `unknown/unknown`). If those
  are missing, the registry stripped them.

BUILDX-008 is the "how to actually push attestations without breaking
the registry" detail; for the broader signing + SBOM workflow (cosign,
syft, sigstore keyless), reach for the dedicated tooling docs.

**When NOT to apply.**

- Projects with no supply-chain threat model — `mode=max` produces large attestations that nobody reads; the default min-mode provenance is enough until there's a reason.
- Local-only images loaded with `--load` — attestations matter for what you publish. Loading an attested image needs the containerd image store; on the classic store, build with `--provenance=false --sbom=false`.
- Registries that genuinely refuse attestations entirely (some air-gapped self-hosted setups) — disable them (`--provenance=false`) and sign the image out-of-band with cosign instead. The cosign signature lands in a separate ref, sidestepping the manifest-index issue.
