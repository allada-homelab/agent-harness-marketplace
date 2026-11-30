# Part 3: Base Images & Runtime Flavors

Exhaustive tiering of base image families, their trade-offs, and where each belongs in our rules and examples.

---

## Tier 1 — Primary Production Defaults (Recommended: INCLUDE across examples)

### 1. Official Language `*-slim` (Debian Trixie / Bookworm)
- **Examples:** `python:3.13-slim-trixie@sha256:...`, `node:22-trixie-slim@sha256:...` (or `bookworm-slim`)
- **Recommendation:** **Include as default runtime base for Python and Node.js examples.**
- **Why:** glibc compatibility means prebuilt `manylinux` wheels and native Node addons work out of the box without compiling from source. ~70–150 MB uncompressed, predictable `apt-get` for runtime `.so` libs if needed.
- **Key rule nuance:** Always include the **OS codename** (`-trixie` / `-bookworm`) alongside the language minor version — a bare `python:3.13-slim` tag silently jumps Debian major releases (changing glibc/OpenSSL ABI).

### 2. Google Distroless (`gcr.io/distroless/*`)
- **Examples:** `static-debian12:nonroot`, `cc-debian12:nonroot`, `base-debian12:nonroot`, `nodejs22-debian12:nonroot`
- **Recommendation:** **Include as default runtime base for Go (`static:nonroot`) and Rust (`cc:nonroot`), and document as hardened option for Node.**
- **Why:** Contains no shell, no package manager, and minimal attack surface (~2–30 MB). Ships `/etc/ssl/certs/ca-certificates.crt`, `/usr/share/zoneinfo`, and UID/GID `65532` (`nonroot`) preconfigured.
- **Caveats to document:**
  - No `tini` built in — copy static `tini` if the app forks child processes (`DOCKER-006`).
  - No `curl`/`sh` — requires binary self-healthcheck or Kubernetes probes (`DOCKER-007`).
  - `:debug` variants add BusyBox for emergency debugging without touching prod tags.
  - `distroless/python3` is ~50+ MB and uses `/usr/bin/python3` (not `/usr/local/bin/python3`), which breaks venvs built on `python:*-slim` unless built on matching Debian system Python (`UV-007`).

### 3. `scratch`
- **Recommendation:** **Include as an explicit alternative / callout in `go.md` and `go.Dockerfile` (and static musl Rust).**
- **Why:** True ~0 MB overhead and zero OS CVEs, *but* naive `FROM scratch` Dockerfiles break in production. Must explicitly show copying from builder:
  1. `/etc/ssl/certs/ca-certificates.crt` (otherwise every outbound HTTPS call fails).
  2. `/usr/share/zoneinfo` (or Go `import _ "time/tzdata"` embedded in binary).
  3. Minimal `/etc/passwd` + `/etc/group` (or numeric `USER 65532:65532` when the app doesn't look up usernames).
  4. An empty `/tmp` dir owned by `65532:65532` if the app needs temp storage without a tmpfs mount.

### 4. Unprivileged Static Web Servers (`nginxinc/nginx-unprivileged`, Caddy)
- **Recommendation:** **Include `nginxinc/nginx-unprivileged` in `react-spa-nginx.Dockerfile`; mention Caddy as a clean alternative.**
- **Why:** Standard `nginx` binds port 80 as root and drops workers; `nginx-unprivileged` runs non-root (UID `101:101`) on port `8080`, aligns with `DOCKER-005` and Kubernetes `runAsNonRoot`, and pairs cleanly with `STOPSIGNAL SIGQUIT`, `/__healthz`, and `--read-only` rootfs.

---

## Tier 2 — High-Value Alternatives (Recommended: INCLUDE rules/trade-offs, selective use)

### 5. Alpine Linux (`alpine:3.x`, `node:*-alpine`, `golang:*-alpine`)
- **Recommendation:** **Include `apk` rules + updated trade-off guidance (extending `DOCKER-011`).**
- **Why:** Very small (~5–15 MB) and genuinely good for pure Go/C static tools, musl-verified Node, or Python when all dependencies ship `musllinux` wheels (PEP 656). Still has real production caveats worth documenting clearly:
  - musl DNS resolver quirks (historically `ndots` / TCP fallback edge cases).
  - Smaller default thread stack size (128 KB vs glibc 8 MB) can crash deep-recursion workloads.
  - musl's `malloc` has contention under heavy multithreaded allocations (Rust/Python/Node).
  - Pin `alpine:3.21` (minor), not `alpine:3` or `alpine:latest`.

### 6. Docker Hardened Images (`dhi.io/*`) & Chainguard (`cgr.dev/chainguard/*`)
- **Recommendation:** **Include balanced comparison & guidance (extending `DOCKER-011` / `SEC-023`), but keep default standalone examples anonymously pullable.**
- **Why:** Both offer near-zero-CVE distroless/minimal runtimes with SBOMs and SLSA provenance, plus `-dev` builder variants. Critical operational caveats to spell out:
  - **DHI (`dhi.io`):** Apache-2.0 community tier, but requires `docker login dhi.io` (Docker account dependency in CI).
  - **Chainguard (`cgr.dev`):** Free tier publishes only floating `:latest` / `:latest-dev` tags; version-pinned tags require a paid tier (conflicts with `DOCKER-002` version-stability unless pinned by digest with frequent Renovate churn).

### 7. Tool-Derived Official Images (`ghcr.io/astral-sh/uv:python3.13-trixie-slim`, `oven/bun:*-slim`)
- **Recommendation:** **Include `oven/bun:*-slim` for Bun; explain when to prefer `COPY --from=ghcr.io/astral-sh/uv` vs derived `uv` bases.**
- **Why:** For `uv`, copying the binary out of the distroless `ghcr.io/astral-sh/uv` image onto your pinned `python:*-slim-trixie` gives tighter base control and strips `uv` completely from the final multi-stage image. Derived `uv` bases are great for single-stage dev/CI containers (and already set `UV_TOOL_BIN_DIR=/usr/local/bin`).

---

## Tier 3 — Specialized / Situational (Recommended: BRIEF MENTION or DEFER)

| Base Family | Recommendation | Why |
|---|---|---|
| **Full Official Images (`python:3.13`, `node:22`, `golang:1.25`)** | **Document clearly: fine for `builder` stages, avoid in `final` stages** | Using a full image in `builder` avoids slow `apt-get install build-essential git` steps while keeping the `final` stage slim/distroless. |
| **Ubuntu Chiseled (`ubuntu/dotnet`, `chisel` slices)** | **Defer / 2-line mention** | Strong distroless alternative in Canonical/.NET ecosystems; niche outside that. |
| **Red Hat UBI (`registry.access.redhat.com/ubi9/ubi-minimal`)** | **Defer / 2-line mention** | Enterprise/OpenShift compliance standard; only needed if targeting RHEL ecosystems. |
| **`busybox` / `static-web-server`** | **Brief mention alongside Nginx/Caddy** | Ultra-minimal (~2–5 MB) static file serving for simple SPAs when Nginx features aren't needed. |

---

## Quick Decision Checklist (Part 3)

- [x] `*-slim-<codename>` default for Python & Node (Tier 1)
- [x] Google Distroless `:nonroot` default for Go (`static`) & Rust (`cc`) (Tier 1)
- [x] `scratch` documented with certs/tzdata/passwd requirements (Tier 1)
- [x] `nginxinc/nginx-unprivileged` for React/Vite SPA (Tier 1 — want a Caddy alternative snippet too?)
- [x] Alpine `apk` + musl trade-offs (Tier 2)
- [_] DHI & Chainguard guidance with auth/tag caveats (Tier 2)
- [ ] Any Tier 3 bases you want promoted?

# My Review
I generally agree with your recommendations, I agree with your quick decision checklist of all of tier 1 + tier 2. For each of these, do research on the absolute proper and optimized way to install everything properly and make use of caches (ex: like the uv two step install of deps), as well as note the common foot-guns. Also include the full official images for the purpose of building in a multi stage build, but make sure to emphasize that its only for building and that it will be copied into a final non-full image
