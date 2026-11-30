---
type: Best-Practice Rule
title: Ship static Go binaries on `distroless/static:nonroot` (or properly wired `scratch`)
description: Ship static Go binaries on `gcr.io/distroless/static-debian13:nonroot` by default (or `scratch` with CA certs, tzdata, and numeric `USER 65532:65532`) and use a self-contained `-healthcheck` binary flag.
tags: [image-size, least-privilege]
x-bp-when: go
---

**What.** Copy the compiled static binary into
`gcr.io/distroless/static-debian13:nonroot` (which provides CA certificates,
timezone data, and non-root UID/GID `65532:65532` in ~2 MB). If you choose
`scratch`, explicitly copy `/etc/ssl/certs/ca-certificates.crt`, timezone data
(or `import _ "time/tzdata"`), and `/etc/passwd` + numeric `USER 65532:65532`.
Use a built-in binary flag (e.g., `-healthcheck`) for `HEALTHCHECK` instead of
`curl`/`wget` (for gRPC services on Kubernetes, prefer native gRPC health probes
per [GRPC-015](../../../grpc-best-practices/references/tooling/GRPC-015--reflection-and-health.md)).

**Why.** Naive `FROM scratch` images fail in production in three classic ways:
1. Every outbound HTTPS request fails with `x509: certificate signed by unknown authority` (no CA bundle).
2. `time.LoadLocation("America/New_York")` fails (no `tzdata`).
3. `HEALTHCHECK CMD curl ...` stays permanently `unhealthy` because neither `curl` nor `/bin/sh` exists.

**How.**

```dockerfile
FROM gcr.io/distroless/static-debian13:nonroot@sha256:8ce6dd87e9823c5b48dcfb2c8604714ccb351ce59607327bcc4957448da279b5 AS final
COPY --from=builder --link --chown=65532:65532 /out/app /usr/local/bin/app
USER 65532:65532
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["/usr/local/bin/app", "-healthcheck"]
ENTRYPOINT ["/usr/local/bin/app"]
```

If targeting `scratch` instead:

```dockerfile
FROM scratch AS final
COPY --from=builder /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/
COPY --from=builder /usr/share/zoneinfo /usr/share/zoneinfo
COPY --from=builder --link --chown=65532:65532 /out/app /usr/local/bin/app
USER 65532:65532
ENTRYPOINT ["/usr/local/bin/app"]
```

**When NOT to apply.** CGO binaries that dynamically link glibc (`distroless/cc-debian13:nonroot`
or `debian:trixie-slim` is required instead), or apps that exec external system
tools at runtime.
