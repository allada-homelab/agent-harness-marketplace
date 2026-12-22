---
type: Best-Practice Rule
title: Reference only published, non-debug distroless image tags
description: Name only a distroless image from the README's published table (`-debian13` suffix, tag `latest`/`nonroot`), never a deprecated image or tag, and never `:debug`/`:debug-nonroot` in a production final stage.
tags: [supply-chain, pinning]
x-bp-when: dockerfile
generated: {by: "process:rules-sweep", at: "2026-12-21T14:53:59.764778Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:53:59.764778Z", x-bp-against: "distroless@6e0856fa6150; Docker Engine 29.9.0, Compose v5.6.0, cosign v3.1.7"}
---

**What.** Every `gcr.io/distroless/...` reference must name an image and tag
that the distroless project currently publishes, and a production final stage
must not use a `:debug` or `:debug-nonroot` tag. The authoritative list is the
"What images are available?" table in the distroless README; read it rather
than trusting a copy here, because it changes with each Debian release. Each
published image carries the `-debianNN` suffix (DOCKER-047 owns that pin), with
tag `latest`, `nonroot`, `debug` or `debug-nonroot`, optionally an architecture
suffix (`:nonroot-amd64`) and a digest. Flag any other image or tag, for example
an older `-debian12`, `java11` or `nodejs20` reference.

**Why.** The README says which tags are maintained:

Source: https://github.com/GoogleContainerTools/distroless/blob/6e0856fa61503fea861c0dbd87278c1ccca3a51e/README.md#L26-L49

> The following images are currently published and updated by the distroless project
> …
> Any other tags are considered deprecated and are no longer updated

A deprecated tag gets no Debian security fixes, which silently undoes SEC-023.
A digest pin plus Renovate does not catch it, because the tag never moves, so
only a read of the `FROM` line does. The README's support-policy page was not in
the checkout, so the end-of-support date of an older Debian is unconfirmed.

The `:debug` tags add a busybox shell for debugging:

Source: https://github.com/GoogleContainerTools/distroless/blob/6e0856fa61503fea861c0dbd87278c1ccca3a51e/README.md#L176-L208

> Distroless images are minimal and lack shell access. The `:debug` image set for each language provides a busybox shell to enter.

Shipping one to production brings back the shell that DOCKER-011 and SEC-023
choose distroless to remove. **That production ban is an inference from
DOCKER-011 and SEC-023, not README advice:** the README presents `:debug` only
as a debugging aid and never says not to deploy it. Observed on Docker Engine
29.9.0: `:debug-nonroot` runs `sh` as uid 65532 (`/busybox/sh`), while plain
`:nonroot` fails with `exec: "sh": executable file not found in $PATH` (exit 127).

**How.**

```dockerfile
# good — published image, Debian suffix, nonroot tag
FROM gcr.io/distroless/static-debian13:nonroot@sha256:...
```

```dockerfile
# bad — Debian 12 image no longer on the README's published list
FROM gcr.io/distroless/static-debian12:nonroot
# bad — adds a busybox shell to a production image
FROM gcr.io/distroless/static-debian13:debug-nonroot
```

To debug, temporarily rebuild the final stage `FROM ...:debug` and run with
`--entrypoint=sh`, or use `docker debug` or an ephemeral debug container
against the unchanged image. The README names the debug form of an existing tag
`debug-<tag>` (`:debug-nonroot`). Shell-form `CMD` still needs exec form even on
a `:debug` base (DOCKER-013).

**When NOT to apply.** A dedicated debug image or compose profile that is never
deployed. Images built `FROM scratch` or from another vendor's distroless-style
base (SEC-023) are not covered; this rule is about `gcr.io/distroless`.
