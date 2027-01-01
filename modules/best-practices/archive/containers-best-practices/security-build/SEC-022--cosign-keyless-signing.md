---
type: Best-Practice Rule
title: Sign images with keyless cosign and verify with an explicit identity
description: Sign images with keyless cosign and verify with explicit `--certificate-identity` + `--certificate-oidc-issuer` (Docker Content Trust was removed in Engine 29; its Notary v1 service at `notary.docker.io` shut down and answers HTTP 410); verify third-party bases against the publisher's identity before adopting a new digest pin.
tags: [supply-chain, auth, publishing]
x-bp-when: ci-build
generated: {by: "process:rules-sweep", at: "2026-12-21T14:53:59.557792Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:34:05.349672Z", x-bp-against: "docs.docker.com retired.md and content trust page (main); notary.docker.io HTTP 410"}
  - {by: "process:defect-fix", at: "2026-12-21T11:55:23.622321Z", x-bp-against: "notary.docker.io HTTP 410 (2026-12-21)"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:53:59.557792Z", x-bp-against: "distroless@6e0856fa6150; Docker Engine 29.9.0, Compose v5.6.0, cosign v3.1.7"}
sources:
  - {id: "docker-dct-retired", resource: "https://docs.docker.com/retired/"}
---

**What.** Sign release images in CI with keyless cosign (a short-lived
Fulcio certificate from your OIDC identity, recorded in the Rekor
transparency log), and verify with the **required**
`--certificate-identity` and `--certificate-oidc-issuer` flags. Cosign
≥2.6.0 / ≥3.0.1 targets Rekor v2 (GA late 2025).

**Why.** Docker Content Trust was removed from the Docker CLI in Engine
29, so cosign/Notation are the supported image-signing path. Checked
live on Engine 29.9.0: `docker trust inspect` fails with
`docker: unknown command: docker trust`. The docs still describe DCT as
"being retired", with the Notary v1 service at `notary.docker.io`
scheduled to shut down on December 8, 2026
([Content trust](https://docs.docker.com/engine/security/trust/)); that
date has passed, and `notary.docker.io` now answers HTTP 410 (checked
2026-12-21). So don't sign or verify with `DOCKER_CONTENT_TRUST` or `docker trust` on
older engines either. The subtle
footgun is verification: `cosign verify` *without* pinning the identity
and issuer will accept *any* valid keyless signature — including an
attacker's — so the signature proves "someone signed it," not "*we*
signed it." The identity flags are what bind the signature to your CI's
OIDC subject.

**How.**

```bash
# sign in CI (OIDC identity, no long-lived key)
cosign sign ghcr.io/org/app@sha256:...

# verify — identity + issuer are REQUIRED, not optional
cosign verify ghcr.io/org/app@sha256:... \
  --certificate-identity-regexp 'https://github.com/org/.*' \
  --certificate-oidc-issuer 'https://token.actions.githubusercontent.com'
```

Verify third-party bases the same way before adopting a new digest pin
(SEC-010), against the *publisher's* identity. For images with GitHub
artifact attestations, `--owner` is that binding. Checked live: the uv
image verified with `--owner astral-sh` (rc=0) and failed with a wrong
owner (rc=1, HTTP 404). UV-001 applies this to the uv image:

```bash
gh attestation verify --owner astral-sh oci://ghcr.io/astral-sh/uv:0.13.7
```

Distroless images are signed with cosign keyless, and the identity is not
discoverable from the image, so take it from the README. Do this whenever a
Dockerfile builds `FROM gcr.io/distroless/...` (GOC-004, RUST-004, SEC-023):

Source: https://github.com/GoogleContainerTools/distroless/blob/6e0856fa61503fea861c0dbd87278c1ccca3a51e/README.md#L56-L62

> We recommend verifying any distroless image you use before building your image. You can verify the keyless signature of any distroless image with:
> …
> cosign verify $IMAGE_NAME --certificate-oidc-issuer https://accounts.google.com --certificate-identity keyless@distroless.iam.gserviceaccount.com

```bash
cosign verify gcr.io/distroless/static-debian13:nonroot@sha256:... \
  --certificate-oidc-issuer https://accounts.google.com \
  --certificate-identity keyless@distroless.iam.gserviceaccount.com
```

Checked live (cosign v3.1.7, run from `gcr.io/projectsigstore/cosign`): the
Google identity verified (rc=0, "The cosign claims were validated"); a wrong
identity failed (rc=12, "none of the expected identities matched"). The
step is taken once, when a distroless pin is adopted or bumped.

**When NOT to apply.** Projects with no supply-chain threat model, or
fully air-gapped builds with no Fulcio/Rekor reachability — there, sign
with a managed key out-of-band instead, but still verify with a pinned
key. Never verify without pinning identity/key.
