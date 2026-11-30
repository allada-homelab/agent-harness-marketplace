# Reference Dockerfile Examples

Complete, rule-annotated, standalone Dockerfiles that compose the general
(`DOCKER-*`, `SEC-*`) and language-specific (`UV-*`, `GOC-*`, `NODE-*`,
`RUST-*`) rules from [`../SKILL.md`](../SKILL.md). Every example pins real
multi-arch OCI manifest-list digests (DOCKER-047, SEC-010) and is verified with
both `docker buildx build --check` (DOCKER-029) and ephemeral fixture build+run
smoke tests via [`../../../tools/verify-container-examples.sh`](../../../tools/verify-container-examples.sh).

> **Keep digests fresh (DOCKER-002):** Replace the pinned digests with your
> project's current pins (`docker buildx imagetools inspect <image>:<tag> --format '{{.Manifest.Digest}}'`)
> and pair every Dockerfile with Renovate or Dependabot digest updates plus
> scheduled rebuilds.

---

## Example Selection Matrix

| File | Stack / Archetype | Key Patterns Demonstrated |
|---|---|---|
| [`.dockerignore`](./.dockerignore) | All projects (baseline) | Comprehensive denylist excluding `.git`, `.env*`, `.venv`, `node_modules`, `target`, build caches (SEC-001, SEC-013, SEC-015) |
| [`python-uv.Dockerfile`](./python-uv.Dockerfile) | **Python + `uv`** *(recommended Python default)* | Shared `base` stage, distroless `uv` copy onto `/bin/`, two-pass bind-mount sync, `UV_*` env vars, `--no-editable` venv-only runtime, `COPY --link --chown`, `tini`, `USER 10001:10001`, `urllib` `HEALTHCHECK` |
| [`python-uv-native.Dockerfile`](./python-uv-native.Dockerfile) | **Python + `uv` + native C deps** | Full official `python:3.13-trixie` strictly for `builder` (DOCKER-044), `apt` `docker-clean` removal + `Keep-Downloaded-Packages` + locked `apt` cache mounts (DOCKER-018), `-dev` headers in builder vs runtime `.so` (`libpq5`) in non-full `slim` `final` |
| [`python-pip.Dockerfile`](./python-pip.Dockerfile) | **Legacy Python + `pip`** *(strongly prefer migrating to `uv`)* | Isolated `/opt/venv` on `PATH`, `PIP_DISABLE_PIP_VERSION_CHECK=1`, two-pass bind-mount `requirements.txt` (`--require-hashes`) + `/root/.cache/pip` mount (never `PIP_NO_CACHE_DIR=1`!), `compileall`, stripping `pip`/`setuptools`/`wheel` |
| [`go.Dockerfile`](./go.Dockerfile) | **Go static service** | `FROM --platform=$BUILDPLATFORM` zero-QEMU cross-compile (`GOOS`/`GOARCH`), dual caches (`/go/pkg/mod` + `${TARGETOS}-${TARGETARCH}` `go-build`), `-trimpath -ldflags="-s -w"`, `distroless/static-debian13:nonroot` (+ `scratch` notes), binary `-healthcheck`, Go 1.25+ `GOMAXPROCS`/`GOMEMLIMIT` |
| [`node-ts-npm.Dockerfile`](./node-ts-npm.Dockerfile) | **Node.js + TypeScript (`npm`)** | Parallel `build` + `deps-prod` stages (DOCKER-043, `sharing=shared`), `/root/.npm` cache mount, `npm ci --omit=dev`, `NODE_ENV=production` in `final` only, `tini` + direct `node dist/index.js` (never `npm start`), native `fetch()` `HEALTHCHECK` |
| [`bun-ts.Dockerfile`](./bun-ts.Dockerfile) | **Bun + TypeScript** | Bundled `bun build --target bun --minify` (zero `node_modules` in final!), `/root/.bun/install/cache` mount, text `bun.lock` + `--frozen-lockfile`, `oven/bun:1-slim` (+ `-distroless`, `--packages=external`, and `bun build --compile` notes), `USER 1000:1000`, `bun -e "fetch(...)"` `HEALTHCHECK` |
| [`react-spa-nginx.Dockerfile`](./react-spa-nginx.Dockerfile) | **React / Vite Static SPA** | Node builder (`ARG VITE_API_URL` after `npm ci`, non-secret warning) → `nginxinc/nginx-unprivileged:1.29-alpine` (UID 101, port 8080, inherits `SIGQUIT` & `/tmp` paths for `--read-only`), inline SPA `try_files`, `/assets/` `immutable` + `index.html` `no-cache`, local `/__healthz` |
| [`rust.Dockerfile`](./rust.Dockerfile) | **Rust (`cargo-chef`)** | Pinned `lukemathwalker/cargo-chef`, `planner` → `builder` with cargo registry/git/`target` cache mounts + mandatory in-`RUN` binary copy-out (+ ephemeral GHA `type=gha` note), `--locked`, `distroless/cc-debian13:nonroot`, binary `--healthcheck` |
| [`polyglot-python-react.Dockerfile`](./polyglot-python-react.Dockerfile) | **Polyglot: React/Vite + Python/`uv`** | Parallel BuildKit DAG with narrow `frontend/` and `backend/` copies so edits never cross-invalidate, zero Node/npm in final slim Python image |
| [`polyglot-go-react.Dockerfile`](./polyglot-go-react.Dockerfile) | **Polyglot: React/Vite + Go** | Parallel BuildKit DAG with both frontend and Go compiling on `$BUILDPLATFORM` (zero QEMU!), assembled into ~15 MB `distroless/static-debian13:nonroot` |
| [`cli-tools.Dockerfile`](./cli-tools.Dockerfile) | **Multi-target (`dev`/`prod`) & CLI tooling** | Shared pinned `base`, ephemeral `--mount=from=` for `uv` (DOCKER-041), `uv tool install` with `UV_TOOL_BIN_DIR=/opt/uv-bin` outside `UV_TOOL_DIR=/opt/uv-tools` (UV-009), `COPY --from` pinned CLI OCI image (`yq`), `ADD --checksum=sha256:...` pattern, clean `prod` target with zero dev tools |

*(Complete recipes for **`pnpm` monorepos** — including Node 25+ without Corepack, `pnpm deploy --prod`, and `COPY --parents` — and **Next.js `output: "standalone"`** live in [`../references/node-js.md`](../references/node-js.md) under `NODE-004` and `NODE-007`.)*

---

## BuildKit Cache Mount Cheatsheet

Always redeclare `ARG TARGETARCH` (and `ARG TARGETOS` when cross-compiling) inside each stage that uses a cache `id=` (DOCKER-017, DOCKER-036), and pass `uid=`/`gid=` if the `RUN` executes after a non-root `USER` (DOCKER-009).

| Ecosystem | Cache Mount Target | Recommended `id=` | Critical Pitfall |
|---|---|---|---|
| **`uv`** | `/root/.cache/uv` | `uv-${TARGETARCH:-amd64}` | Set `ENV UV_LINK_MODE=copy` to silence cross-FS link warnings (UV-003). |
| **`pip`** | `/root/.cache/pip` | `pip-${TARGETARCH:-amd64}` | **Never** set `PIP_NO_CACHE_DIR=1` alongside a cache mount (UV-015). |
| **`apt`** | `/var/cache/apt` + `/var/lib/apt` | `apt-cache-${TARGETARCH:-amd64}` / `apt-lib-${TARGETARCH:-amd64}` | Remove `/etc/apt/apt.conf.d/docker-clean` + set `Keep-Downloaded-Packages "true"` first; never `rm -rf /var/lib/apt/lists/*` inside the mounted step (DOCKER-018). |
| **`apk`** | `/var/cache/apk` | `apk-${TARGETARCH:-amd64}` | Create `ln -s /var/cache/apk /etc/apk/cache` first and **omit `--no-cache`** (otherwise `apk` caches only the index, no `.apk` packages — DOCKER-042). |
| **Go** | `/go/pkg/mod` + `/root/.cache/go-build` | `gomod` + `gobuild-${TARGETOS:-linux}-${TARGETARCH:-amd64}` | Module cache is arch-independent; build cache must be OS/arch-scoped. Never pair cache-only modules with `--network=none` (DOCKER-009, GOC-002). |
| **`npm`** | `/root/.npm` | `npm-${TARGETARCH:-amd64}` | Never set `NODE_ENV=production` during dev-dep install (NODE-002); keep default `sharing=shared` so sibling stages run concurrently. |
| **`pnpm`** | `/pnpm/store` | `pnpm-${TARGETARCH:-amd64}` | Set `ENV pnpm_config_store_dir=/pnpm/store` (pnpm ≥11) and `npm_config_store_dir=/pnpm/store` (pnpm ≤10) so pnpm actually uses the mount (NODE-004). |
| **`bun`** | `/root/.bun/install/cache` | `bun-${TARGETARCH:-amd64}` | `--mount` must immediately follow `RUN`; keep default `sharing=shared` when sibling stages share the cache (NODE-005). |
| **Cargo** | `/usr/local/cargo/registry`, `/usr/local/cargo/git`, optionally `/app/target` | `cargo-reg-${TARGETARCH:-amd64}`, `cargo-git-...`, `cargo-target-...` | Copy binary out of `/app/target` inside the **same `RUN`**; omit `/app/target` cache mount on ephemeral GHA runners using `type=gha,mode=max` (RUST-002). |

---

## Strict Allowlist `.dockerignore` Alternative

The baseline [`.dockerignore`](./.dockerignore) uses a comprehensive denylist.
For monorepos or security-sensitive services, an **allowlist** `.dockerignore`
is even stronger — nothing enters the build context unless explicitly allowed
(SEC-001, SEC-015):

```dockerignore
# Ignore everything by default
*

# Explicitly allow only what the Dockerfile reads
!pyproject.toml
!uv.lock
!README.md
!src/**

# Still strip nested caches inside allowed subtrees
**/__pycache__
**/*.py[cod]
```

---

## Full Official Images: Builder-Only Rule (`DOCKER-044`)

Full official images (`python:3.13-trixie`, `node:24-trixie`, `golang:1.26-trixie`)
are **fine in `builder` stages** when you need `gcc`, `make`, `git`, or C
headers (see [`python-uv-native.Dockerfile`](./python-uv-native.Dockerfile)),
avoiding slow `apt-get install build-essential` layers. **Never use a full
official image as your final runtime stage** — always copy the built artifact
into a non-full minimal base (`*-slim-<codename>`, `gcr.io/distroless/*:nonroot`,
`nginxinc/nginx-unprivileged`, or `scratch`).

---

## Workers, Queue Consumers & Migration Jobs

Background workers (Celery, Temporal, BullMQ, Go consumers) and one-shot
database migration jobs reuse the **exact same build stages** as the API
example, changing only runtime metadata:

- **Workers:** Omit `EXPOSE`; raise `stop_grace_period` in Compose (COMPOSE-042)
  so in-flight jobs finish on `SIGTERM`; keep `tini` (DOCKER-006) and replace
  HTTP `HEALTHCHECK` with a worker liveness probe (or disable if using a
  heartbeat file).
- **One-shot migrations / CLIs:** Reuse the API image with a one-shot command
  and disable the inherited `HEALTHCHECK` in Compose (`healthcheck: { disable: true }`,
  DOCKER-007, COMPOSE-012).

---

## OCI Labels, Reproducibility & SBOMs

- **OCI labels (`DOCKER-023`):** Every example declares `ARG IMAGE_SOURCE`,
  `ARG IMAGE_REVISION`, `ARG IMAGE_VERSION` and `LABEL org.opencontainers.image.*`
  **after the final `RUN`**, so per-commit SHAs never invalidate build layers.
- **Reproducible timestamps (`DOCKER-030`):** Pass `--build-arg SOURCE_DATE_EPOCH=$(git log -1 --pretty=%ct)`
  and `--output type=image,...,rewrite-timestamp=true` when publishing releases.
- **SBOM scanning on distroless/scratch (`BUILDX-008`):** Add
  `ARG BUILDKIT_SBOM_SCAN_STAGE=true` to `builder` stages when generating
  SBOMs for images whose final stage has no OS package database.

---

## Verifying Examples Locally

Run BuildKit's built-in Dockerfile linter (DOCKER-029) across all examples:

```bash
./modules/best-practices/tools/verify-container-examples.sh --check-only
```

Or run the full end-to-end fixture build + runtime smoke check (builds every
Dockerfile against minimal temporary fixtures, executes each container under
`--read-only`, verifies healthchecks/UIDs, and cleans up all temporary files,
containers, and images):

```bash
# Verify all 11 Dockerfiles (pass one or more names to run a subset, e.g. cli-tools go)
./modules/best-practices/tools/verify-container-examples.sh
```
