---
type: Best-Practice Rule
title: "Minimize the final image: distroless / alpine / slim"
description: "Minimize the final image: distroless / alpine / slim — choose with eyes open."
tags: [image-size, supply-chain]
x-bp-when: dockerfile
generated: {by: "process:rules-sweep", at: "2026-12-21T14:56:26.350423Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:56:26.350423Z", x-bp-against: "distroless@6e0856fa6150; nginx-unprivileged@2c14cd91735f; Docker Engine 29.9.0"}
---

**What.** Use the smallest base image that meets your runtime needs.
Roughly: distroless < alpine < `*-slim` < full distro.

**Why.** Smaller images = faster pulls, less attack surface, fewer CVEs to
triage. Distroless images contain no shell, package manager, or `coreutils`
— attackers can't `curl | sh` even if they get code execution.

**How.** Tradeoff cheat sheet (sizes are approximate; verify for your specific tag):

| Choice | Approx size | Pros | Cons | When to pick |
|---|---|---|---|---|
| `*-slim` (Debian) | 70–150 MB | Familiar tooling, glibc, full wheel compatibility | Larger than minimal alternatives | Default — works with the widest software set |
| Alpine | 5–15 MB | Very small | musl libc; some Python/Node native deps still ship glibc-only wheels | Pure Go/Rust; Node when tested with musl; Python only when you've verified your full dependency tree has musllinux wheels |
| Distroless (`static`/`base`/`cc`) | 2–30 MB | No shell, no package manager, smaller attack surface | No shell = harder to debug; need glibc-aware build stage | Production runtime for compiled binaries; Python via `gcr.io/distroless/python3` (~50 MB+, not as tiny) |
| Docker Hardened Images (`dhi.io/*`) | Varies by variant | Minimal/distroless runtime variants, non-root by default, SBOMs + SLSA Build L3 provenance; community tier is Apache 2.0 | Pull needs `docker login dhi.io` (Docker account); runtime variants lack a shell/package manager, so build stages use the `-dev` tags | Production runtime when you want a vendor-patched minimal base with attestations and accept a Docker-account dependency in CI |
| Scratch | ~0 MB | Smallest possible | Bring your own everything (certs, timezone data, libc if needed) | Static Go/Rust binaries; when you really know what you need |

For **Python on Alpine specifically**: the old "always quintuples build
times" advice is now stale. [PEP 656](https://peps.python.org/pep-0656/)
defined the `musllinux` wheel platform tag, and many top-tier packages
(NumPy, pandas, SciPy, Pillow, cryptography, lxml, psycopg, orjson) ship
musllinux wheels today. For applications whose entire dep tree has
musllinux wheels available, Alpine is a perfectly fine Python base.

The honest 2026 guidance: check [PyPI's "Download files" section](https://pypi.org/)
for each top-N dependency — if all show `*-musllinux_*` wheels, Alpine
is fine; if any only ship `*-manylinux_*` wheels, that dependency will
build from source on Alpine (slow, requires a build toolchain in the
image). Long-tail and proprietary packages often still don't ship
musllinux, so `slim` remains the safer default for arbitrary
`pip install -r requirements.txt` workloads.

For Distroless Python: `gcr.io/distroless/python3` is significantly
larger than the `static`/`base`/`cc` variants because it bundles a
CPython runtime — don't expect "distroless = always smallest."

**When NOT to apply.** Dev containers and local debugging builds (you *want*
shell and tools there); a production final stage never uses a distroless
`:debug` tag (SEC-032). Workloads that need many system libraries — sometimes the
"full" image is genuinely the right call.
