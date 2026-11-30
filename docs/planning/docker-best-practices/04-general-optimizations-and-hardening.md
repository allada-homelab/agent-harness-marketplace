# Part 4: General Dockerfile Optimizations & Hardening

Exhaustive tiering of cross-cutting Dockerfile optimizations, security hardening practices, and anti-patterns. Each item is tagged as **Existing** (already a rule in `containers-best-practices` — synthesize into examples) or **NEW** (gap to research and add as a rule).

---

## Tier 1 — Universal Baseline (Recommended: ENFORCE in every example + add NEW rules)

| # | Optimization / Practice | Status | Recommendation & Why |
|---|---|---|---|
| 1 | **`COPY --chown=<uid>:<gid>` instead of `RUN chown -R`** | **NEW** (`DOCKER-*`) | **Add rule + use everywhere.** In overlayfs, `RUN chown -R` copies up every file into a new layer, **doubling the size** of the copied tree. `COPY --chown=10001:10001` sets ownership at copy time with zero duplication (numeric IDs required with `--link`, `DOCKER-016`). |
| 2 | **Ephemeral tool mounts (`RUN --mount=from=<image>`)** | **NEW** (`DOCKER-*`, promote from `UV-006`) | **Add general rule.** Mounting build-only binaries (`uv`, `pnpm`, `buf`, `protoc`, `tailwindcss`) per-`RUN` via `--mount=from=image@sha256:...,source=...,target=...` keeps them out of every layer completely. |
| 3 | **Multi-stage builds + named stages** | Existing (`DOCKER-001`, `DOCKER-039`) | **Enforce everywhere.** Always `FROM ... AS <name>` and `COPY --from=<name>`. |
| 4 | **`# syntax=docker/dockerfile:1` + BuildKit** | Existing (`DOCKER-027`, `SEC-002`) | **Enforce everywhere.** Required for heredocs, cache/bind/secret mounts, `--link`, `--exclude`, `--parents`. |
| 5 | **Base image OS-codename + multi-arch digest pinning** | Existing (`DOCKER-002`, `SEC-010`) + **NEW nuance** | **Enforce everywhere + generalize multi-arch manifest-list digest caveat** (currently only in `UV-001`) and OS-codename pinning (`-trixie`, not bare `-slim`). |
| 6 | **Cache-friendly layer order + bind-mounted manifests** | Existing (`DOCKER-003`, `DOCKER-004`, `DOCKER-035`) | **Enforce everywhere.** Bind-mount manifests (`pyproject.toml`, `uv.lock`, `go.mod`, `package-lock.json`) for pass-1 dependency installs; copy source last. |
| 7 | **BuildKit cache mounts + `${TARGETARCH}` + `sharing=locked` + non-root `uid/gid`** | Existing (`DOCKER-009`, `DOCKER-017`, `DOCKER-036`) | **Enforce everywhere.** Always redeclare `ARG TARGETARCH` inside the stage; use `uid=`/`gid=` after `USER`. |
| 8 | **APT dual-mode hygiene (`docker-clean` + cache mount vs single-`RUN` clean)** | Existing (`DOCKER-018`, `019`, `020`, `037`) | **Demonstrate cleanly in `python-uv-native.Dockerfile`** + clarify `Keep-Downloaded-Packages "true"` and never `rm -rf /var/lib/apt/lists/*` inside a cache-mounted step. |
| 9 | **Non-root `USER <uid>:<gid>` + real `/etc/passwd` + no `sudo`** | Existing (`DOCKER-005`, `DOCKER-038`) | **Standardize on `10001:10001` (or distroless `65532:65532`)** across all examples. |
| 10 | **PID 1 signal handling (`tini` + exec-form `ENTRYPOINT`/`CMD` + `exec "$@"`)** | Existing (`DOCKER-006`, `DOCKER-013`) + **NEW nuance** | **Enforce everywhere + explicitly ban package-manager wrappers** (`npm start`, `pnpm start`, `uv run`) as production PID 1. |
| 11 | **Zero-dependency `HEALTHCHECK`** | Existing (`DOCKER-007`) | **Show language-native probes in every service example** (Python `urllib`, Node/Bun `fetch`, Go binary `-healthcheck` flag) — never install `curl` just for healthchecks. |
| 12 | **Comprehensive `.dockerignore` (denylist + allowlist)** | Existing (`SEC-001`, `SEC-011`, `SEC-013`, `SEC-015`) + **NEW nuance** | **Ship annotated denylist `.dockerignore` + document strict allowlist pattern** (`*` then `!src/`, `!pyproject.toml`, ...). |
| 13 | **`COPY --link` for independent layers** | Existing (`DOCKER-016`) | **Use in examples** where destination doesn't depend on prior `RUN` directory modes/symlinks. |
| 14 | **HereDoc `RUN <<EOF` + `set -euxo pipefail`** | Existing (`DOCKER-014`, `DOCKER-015`) | **Use for multi-line `RUN` blocks** across examples. |
| 15 | **BuildKit secret & SSH mounts (`--mount=type=secret`, `--mount=type=ssh`)** | Existing (`DOCKER-010`, `SEC-006`, `SEC-020`) | **Include per-language private-registry examples** (`required=true`, `env=`, never `ARG`). |

---

## Tier 2 — High-Value Optimizations (Recommended: ADD NEW RULES + showcase in examples)

| # | Optimization / Practice | Status | Recommendation & Why |
|---|---|---|---|
| 16 | **Alpine `apk` cache hygiene** | **NEW** (`DOCKER-*`) | **Add rule.** Use `apk add --no-cache` without cache mounts, OR `--mount=type=cache,id=apk-${TARGETARCH:-amd64},target=/etc/apk/cache` *without* `--no-cache` or `rm -rf`. |
| 17 | **Parallel multi-stage build DAGs** | **NEW** (`DOCKER-*`) | **Add rule + showcase in `polyglot.Dockerfile`.** BuildKit runs independent stages concurrently and skips unreferenced stages. Structuring independent `frontend` / `backend` / `assets` stages as parallel branches slashes CI wall-clock time. |
| 18 | **Builder `-dev` vs. runtime `.so` dependency split** | **NEW** (`DOCKER-*` or `python-uv-native`) | **Add rule/pattern + showcase in `python-uv-native.Dockerfile`.** Keep `build-essential`, `gcc`, `pkg-config`, and `*-dev` headers strictly in `builder`; install only minimal runtime shared libraries (`libpq5`, `libjpeg62-turbo`) in `final`. |
| 19 | **Read-only rootfs readiness in the Dockerfile** | **NEW** (Dockerfile-side pair to `SEC-031`) | **Add rule/guidance + reflect in examples.** Pre-compile bytecode (`UV_COMPILE_BYTECODE=1`) + `PYTHONDONTWRITEBYTECODE=1`, point Nginx/app temp paths to `/tmp`, ensure runtime never writes outside `/tmp` or explicit volumes. |
| 20 | **`STOPSIGNAL` awareness** | **NEW** (`DOCKER-*`) | **Add rule + use in `react-spa-nginx.Dockerfile`.** Default `SIGTERM` kills active Nginx connections immediately; Nginx wants `STOPSIGNAL SIGQUIT` for graceful worker drain. |
| 21 | **Multi-target Dockerfiles (`base` → `dev` / `test` / `prod`)** | **NEW** (pattern in `cli-tools.Dockerfile` / README) | **Include pattern.** One Dockerfile with `--target dev` / `--target prod` prevents drift between dev and prod base images, env vars, and OS packages. |
| 22 | **Binary & runtime artifact stripping** | **NEW** (per-language rules) | **Include in `go.md`, `rust.md`, `node-js.md`.** `-trimpath -ldflags="-s -w"` (Go), `strip = true` (Rust), `NODE_ENV=production` + omitting tests/source maps (Node), `--no-editable` + `UV_NO_DEV=1` (Python). |
| 23 | **Monorepo selective copy (`COPY --parents` + `COPY --exclude`)** | Existing (`DOCKER-028`, `DOCKER-031`) | **Showcase in monorepo/workspace snippets** (e.g., `COPY --parents packages/*/package.json ./` preserves directory layout without flattening!). |
| 24 | **Cross-compilation over QEMU (`FROM --platform=$BUILDPLATFORM`)** | Existing (`BUILDX-006`) | **Showcase directly in `go.Dockerfile`** (and document Rust/Node caveats where native builders beat QEMU). |

---

## Tier 3 — Advanced Supply-Chain & Hardening (Recommended: DOCUMENT / REFERENCE, keep starter examples clean)

| # | Optimization / Practice | Status | Recommendation & Why |
|---|---|---|---|
| 25 | **Strip setuid / setgid bits on non-distroless bases** | **NEW** (`SEC-*` optional) | **Add as optional hardening note/rule in `security-build.md`.** `find / -xdev -perm /6000 -type f -exec chmod a-s {} +` removes `su`/`passwd`/`mount` escalation paths on `*-slim` bases (defense-in-depth alongside `no-new-privileges`). |
| 26 | **OCI image labels placed after last `RUN`** | Existing (`DOCKER-023`) | **Show in `examples/README.md` (or at bottom of examples).** Placing `ARG GIT_SHA` + `LABEL org.opencontainers.image.revision=$GIT_SHA` after the last `RUN` avoids busting the entire build cache on every commit. |
| 27 | **Reproducible builds (`SOURCE_DATE_EPOCH` + `rewrite-timestamp`)** | Existing (`DOCKER-030`) | **Cross-link from `examples/README.md`.** |
| 28 | **SBOM stage scanning (`ARG BUILDKIT_SBOM_SCAN_STAGE=true`)** | Existing (`BUILDX-008`) | **Cross-link from `examples/README.md`** (useful on `builder` stages when final stage is `scratch`/distroless). |
| 29 | **`RUN --network=none` for hermetic offline steps** | Existing (`DOCKER-033`) | **Mention/use on compile steps** after dependency download (`go build`, `cargo build --offline`, `tsc`). |
| 30 | **Custom corporate CA certs & proxy hygiene** | Existing (`SEC-028`) + note | **Brief note in `security-build.md`.** Never declare `ARG HTTP_PROXY`; inject internal CAs via `update-ca-certificates` or secret/config mounts. |
| 31 | **`# check=error=true` + `docker buildx build --check`** | Existing (`DOCKER-029`) | **Run against every standalone example** as part of our verification gate. |

---

## Tier 4 — Anti-Patterns to Explicitly Warn Against (Recommended: Call out in rules & `containers-audit`)

1. **`docker build --squash`** — legacy/deprecated; multi-stage builds are strictly superior and cacheable.
2. **Chaining unrelated `RUN` steps to "minimize layer count"** (`SEC-008`) — destroys cache reuse; group by logical concern + cleanup only.
3. **Installing `curl`, `wget`, `vim`, `sudo`, `net-tools`, `procps` in production runtime stages** — increases CVE count and attacker toolbox; use `docker debug` or ephemeral debug containers instead.
4. **Running `pip install --upgrade pip` in every Docker build** — unnecessary network churn and layer bloat.
5. **Floating base tags without OS codename** (`python:3.12-slim` silently jumping Bookworm → Trixie).
6. **Pinning an arch-specific digest instead of the OCI manifest-list digest** in multi-arch builds.
7. **Running package managers (`npm start`, `pnpm start`, `uv run`) as production PID 1** — swallows signals, adds overhead, ships build tooling into prod.
8. **Passing secrets into `VITE_*` / `NEXT_PUBLIC_*` build `ARG`s** — exposed in client JS bundles AND image provenance/history.

---

## Quick Decision Checklist (Part 4)

- [x] New rule: `COPY --chown` vs `RUN chown -R`
- [x] New rule: Ephemeral tool mounts (`RUN --mount=from=...`)
- [x] New rule: Alpine `apk` cache hygiene (`--no-cache` vs cache mount)
- [x] New rule: Parallel multi-stage build DAGs
- [x] New rule: Builder `-dev` vs runtime `.so` split
- [x] New rule: Read-only rootfs readiness in Dockerfiles
- [x] New rule: `STOPSIGNAL` awareness
- [x] New nuances: OS-codename pinning, manifest-list digests, ban `npm start`/`uv run` as PID 1, allowlist `.dockerignore`
- [ ] Optional Tier 3 rule: Strip setuid/setgid bits (`find / -xdev -perm /6000 ...`) — include or skip?
- [ ] Show `RUN --network=none` directly in compile steps (Go/Rust/TS) or keep as README note?

## My Review
I generally agree with your recommendations, include **OCI image labels placed after last `RUN`** and include the anti patterns.
