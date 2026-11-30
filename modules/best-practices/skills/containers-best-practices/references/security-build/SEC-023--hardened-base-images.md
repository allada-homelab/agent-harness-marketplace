---
type: Best-Practice Rule
title: Prefer a hardened/minimal verified base for production runtimes
description: Prefer a hardened/minimal verified base (Docker Hardened Images — Apache-2.0, distroless runtime variants — Chainguard, distroless) for production runtimes.
tags: [supply-chain, least-privilege, image-size]
x-bp-when: dockerfile
---

**What.** For production runtime images, prefer a minimal, hardened,
attested base over a full general-purpose distro: Docker Hardened Images
(DHI), Chainguard Images, or a `distroless` base — whichever fits your
toolchain.

**Why.** A slim general base still ships a shell, a package manager, and
dozens of libraries you never call — each a CVE to triage and a tool an
attacker can use post-breach. Hardened bases minimize that surface and
ship the attestations (SLSA provenance, signed SBOMs) that CRA/FedRAMP-
style audits expect, collapsing CVE-triage toil. DHI became free and
Apache-2.0-licensed in late 2025: minimal hardened Debian/Alpine-based
images, non-root by default, with SLSA provenance and signed SBOMs. Their
runtime variants are distroless (no shell or package manager); the `-dev`
variants add those for build stages — so build `FROM` a `-dev` tag and
run on the runtime tag. (Google's `distroless` and Chainguard are
separate options with similar goals.) Complements DOCKER-005 (non-root)
and DOCKER-011 (minimize the final image).

Cite: [Docker Hardened Images](https://docs.docker.com/dhi/),
[use a DHI](https://docs.docker.com/dhi/how-to/use/).

**How.**

```dockerfile
# build in a full or -dev image, run on a hardened/minimal one (DOCKER-044)
# Note: for Python venvs, the hardened base must provide the same Python minor at the same path (UV-006, UV-014).
FROM python:3.13-trixie AS build
# ... build the venv ...

# e.g. a DHI, Chainguard, or distroless runtime
FROM <hardened-base>
COPY --from=build --link --chown=65532:65532 /app/.venv /app/.venv
USER 65532:65532
ENTRYPOINT ["/app/.venv/bin/python", "-m", "app"]
```

**When NOT to apply.** Images that genuinely need a shell or package
manager at runtime (debugging sidecars, some init containers) — a
distroless/hardened base makes those harder. Dev and CI images also
typically want the full toolchain; this rule is about *production
runtime* images.
