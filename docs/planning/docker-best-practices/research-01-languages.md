# Research: Part 1 — Languages & Runtimes (Verified Best Practices & Common Footguns)

Verified installation, `PATH`/environment setup, BuildKit cache mounts, two-step dependency patterns, runtime hardening, and common real-world footguns for every approved Part 1 language/runtime.

> **Legend for BuildKit cache mounts:** Always declare `ARG TARGETARCH` (and `ARG TARGETOS` when cross-compiling) inside each stage that uses them (`DOCKER-017`, `DOCKER-036`), and pass `uid=`/`gid=` if a cache mount runs after a non-root `USER` (`DOCKER-009`).

---

## Quick-Reference Summary Matrix

| Stack | Tool Install & `PATH` Setup | BuildKit Cache Mount Target(s) | Two-Step / Layer Caching Pattern | Optimal Final Runtime Base |
|---|---|---|---|---|
| **Python + `uv`** | `COPY --from=ghcr.io/astral-sh/uv:<ver>@sha256:... /uv /uvx /bin/` → runtime `ENV PATH="/app/.venv/bin:$PATH"` | `/root/.cache/uv` (`UV_LINK_MODE=copy`) | Pass 1: bind `pyproject.toml` + `uv.lock`, `uv sync --no-install-project`; Pass 2: copy source, `uv sync` (`UV_NO_EDITABLE=1`) | Shared `python:3.13-slim-trixie` (`COPY --from=builder /app/.venv`) |
| **Plain Python + `pip`** *(use `uv` instead where possible)* | `python -m venv /opt/venv` → `ENV PATH="/opt/venv/bin:$PATH"` (both builder & runtime) | `/root/.cache/pip` (**never** set `PIP_NO_CACHE_DIR=1` with a cache mount!) | Pass 1: bind `requirements.txt`, `pip install --require-hashes -r requirements.txt`; Pass 2: copy source, `pip install --no-deps --no-build-isolation .` + `compileall` | Shared `python:3.13-slim-trixie` (`COPY --from=builder /opt/venv`) |
| **Go** | Official `FROM --platform=$BUILDPLATFORM golang:<ver>-trixie` (`GOPATH=/go`, `PATH` pre-set) | `/go/pkg/mod` (arch-independent) + `/root/.cache/go-build` (scope `id=` by `${TARGETOS}-${TARGETARCH}`) | Pass 1: bind `go.mod` + `go.sum`, `go mod download`; Pass 2: copy source, `CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -trimpath -ldflags="-s -w"` (can run with `--network=none`) | `gcr.io/distroless/static-debian12:nonroot` (or `scratch` + certs/tzdata/passwd) |
| **Node.js + TypeScript (`npm`)** | Official `node:24-trixie-slim` (`node`/`npm` on `PATH`) | `/root/.npm` | Parallel DAG: `build` stage (`npm ci` with `NODE_ENV` unset → `npm run build`) + `deps-prod` stage (`npm ci --omit=dev --no-audit --no-fund`) → `final` | `node:24-trixie-slim` (or `gcr.io/distroless/nodejs24-debian12:nonroot`) |
| **Node.js + TypeScript (`pnpm`)** | **Node 25+ removed Corepack!** In builder: `ENV PNPM_HOME="/pnpm" PATH="$PNPM_HOME:$PATH"` + `npm install -g pnpm@<ver>` (never ship `pnpm` in final) | `/pnpm/store` (explicit `ENV npm_config_store_dir=/pnpm/store` or `pnpm config set store-dir /pnpm/store`) | With cache mount: `pnpm install --frozen-lockfile` + `pnpm deploy --prod /prod/app`; without cache mount: `COPY pnpm-lock.yaml` → `pnpm fetch` → `pnpm install --offline` | `node:24-trixie-slim` (direct `node dist/index.js`, no `pnpm`) |
| **Bun** | `oven/bun:<ver>-slim` (or `-distroless`); `bun` already on `PATH` | `/root/.bun/install/cache` (`BUN_INSTALL_CACHE_DIR`) | Parallel DAG: `deps-dev` (`bun install --frozen-lockfile`) → `build`; `deps-prod` (`bun install --frozen-lockfile --production`) → `final`; or `bun build --compile` | `oven/bun:<ver>-slim` / `oven/bun:<ver>-distroless` (or `distroless/base-debian12:nonroot` for `--compile`) |
| **Rust** | `lukemathwalker/cargo-chef:<ver>-rust-<ver>-slim-trixie` (`cargo`/`rustc` on `PATH`) | `/usr/local/cargo/registry`, `/usr/local/cargo/git`, optionally `/app/target` (see GHA trade-off!) | `planner` (`cargo chef prepare`) → `builder` (`cargo chef cook --release` → `COPY . .` → `cargo build --release --locked && cp target/release/app /out/app`) | `gcr.io/distroless/cc-debian12:nonroot` (glibc) or `distroless/static:nonroot` (musl + mimalloc/jemalloc) |
| **React / Vite SPA** | Node or Bun builder → `nginxinc/nginx-unprivileged:<ver>-alpine` (UID 101, port 8080) | Same as JS PM (`/root/.npm`, `/pnpm/store`, or `/root/.bun/install/cache`) | Builder produces `dist/`; final copies only `dist/` to `/usr/share/nginx/html` + custom `default.conf` | `nginxinc/nginx-unprivileged:<ver>-alpine` (`STOPSIGNAL SIGQUIT`, `/tmp` paths for `--read-only`) |
| **Polyglot (Frontend + Backend)** | Independent `frontend-builder` + `backend-builder` stages | Each stage mounts its own ecosystem cache | Parallel BuildKit DAG: both builders execute concurrently; single minimal `final` stage merges static assets + backend binary/venv | Same as the backend's minimal runtime base |

---

## 1. Python + `uv` (Recommended Default for Python)

**Upstream references:** [Astral uv Docker guide](https://docs.astral.sh/uv/guides/integration/docker/), [uv environment variables](https://docs.astral.sh/uv/reference/environment/).

### Proper Installation & `PATH` Setup
- **Install `uv` from its distroless OCI image** (zero shell, zero Python, zero extra bytes, cacheable and digest-pinnable):
  ```dockerfile
  COPY --from=ghcr.io/astral-sh/uv:<ver>@sha256:<manifest-list-digest> /uv /uvx /bin/
  ```
  Putting `/uv` and `/uvx` directly in `/bin/` puts them on every user's default `PATH` without modifying `PATH` in the builder.
  - *Single-stage alternative (zero-footprint):* mount `uv` ephemerally per `RUN` so the binary never enters any layer:
    ```dockerfile
    RUN --mount=from=ghcr.io/astral-sh/uv:<ver>@sha256:<digest>,source=/uv,target=/bin/uv \
        ...
    ```
- **Share a single pinned `base` stage** (`FROM python:3.13-slim-trixie@sha256:... AS base`) between `builder` and `final`. A venv's `bin/python` is a symlink to `/usr/local/bin/python3`; if builder and final use separate `FROM` lines, a version bump on one silently breaks the copied venv.
- **Runtime `PATH`:** Copy only `/app/.venv` into `final` (`COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv`) and prepend `ENV PATH="/app/.venv/bin:$PATH"`.
- **CLI tool installs (`uv tool install`):** On non-uv base images, set `ENV UV_TOOL_BIN_DIR=/usr/local/bin UV_TOOL_DIR=/opt/uv-tools` so installed CLIs land on `PATH` for every user (uv's own derived images already set `UV_TOOL_BIN_DIR=/usr/local/bin`).

### Optimal Environment Variables (Builder vs. Runtime)
- **Builder stage:**
  ```dockerfile
  ENV UV_LINK_MODE=copy \
      UV_COMPILE_BYTECODE=1 \
      UV_PYTHON_DOWNLOADS=0 \
      UV_NO_MANAGED_PYTHON=1 \
      UV_LOCKED=1 \
      UV_NO_DEV=1 \
      UV_NO_EDITABLE=1
  ```
- **Runtime stage:**
  ```dockerfile
  ENV PATH="/app/.venv/bin:$PATH" \
      PYTHONUNBUFFERED=1 \
      PYTHONDONTWRITEBYTECODE=1
  ```
  *(Since `.pyc` files were already compiled at build time via `UV_COMPILE_BYTECODE=1`, `PYTHONDONTWRITEBYTECODE=1` prevents Python from attempting `.pyc` writes at runtime — clean for `--read-only` rootfs.)*

### Two-Step Cache-Mounted Sync
```dockerfile
ARG TARGETARCH
# Pass 1: third-party deps only (bind-mounted manifests stay out of the layer)
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --no-install-project

# Pass 2: project install (include README.md / license files referenced by pyproject.toml)
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    uv sync
```

### Common Footguns
- **Running `uv run` as production PID 1 (`CMD ["uv", "run", ...]`):** Forces shipping `uv` in the runtime image, spawns a wrapper process, and risks attempting a sync/network check unless `--no-sync` is passed. Put `/app/.venv/bin` on `PATH` and invoke `ENTRYPOINT ["/usr/bin/tini", "--"]` + `CMD ["python", "-m", "myapp"]` (or the installed console script directly).
- **Forgetting `UV_LINK_MODE=copy` with cache mounts:** uv tries to reflink/hardlink across filesystems (cache mount ↔ overlayfs) and logs noisy fallback warnings on every build (`UV-003`).
- **Separate `FROM python:...` pins in builder vs. final:** When one pin bumps before the other, `.venv/bin/python` symlinks point to a missing interpreter version. Always share `FROM ... AS base`.
- **Forgetting `--no-editable` / `UV_NO_EDITABLE=1` when copying only `.venv`:** Default editable installs drop a `.pth` file pointing at `/app/src`; copying only `/app/.venv` to `final` causes `ModuleNotFoundError` at startup (`UV-006`).
- **Using `--only-install-project` in pass 2:** `uv sync` is exact by default and **uninstalls** every third-party dependency installed in pass 1 (`UV-002`).
- **Omitting `README.md` or license files in pass 2:** Build backends read `readme = "README.md"` from `pyproject.toml`; missing it crashes pass 2 (`failed to open file /app/README.md`).
- **Forgetting `UV_PYTHON_DOWNLOADS=0` / `UV_NO_MANAGED_PYTHON=1`:** If `.python-version` or `requires-python` doesn't match the base image, uv silently downloads a managed Python into its builder cache dir; copying `.venv` into `final` leaves a dangling `bin/python` symlink (`UV-007`).
- **Using `UV_PROJECT_ENVIRONMENT=/usr/local` on Debian/Ubuntu images with `apt`-installed Python libs:** `uv sync` removes extraneous packages and breaks system tools (`UV-007`).
- **Forgetting `ARG TARGETARCH` inside the stage:** `${TARGETARCH:-amd64}` always falls back to `amd64` on arm64 builds, colliding multi-arch caches (`DOCKER-017`, `DOCKER-036`).
- **Missing `.venv` in `.dockerignore`:** Copying a macOS or host `.venv` into the build context ships broken binaries and bloats the context (`SEC-011`).

---

## 2. Plain Python + `pip` (Legacy Fallback — Strongly Encourage `uv`)

### Why `uv` Is Strongly Encouraged Over `pip`
Every `pip` rule and example should prominently recommend migrating to `uv`:
1. **10–100× faster** dependency resolution and installation (Rust, parallel downloads/unpacking).
2. **Universal lockfile (`uv.lock`) with SHA-256 hashes** across platforms out of the box — `pip` requires external `pip-tools` (`pip-compile --generate-hashes`) for reproducible locked hashes.
3. **First-class container primitives:** `--no-install-project`, `--no-editable`, `--compile-bytecode`, `--locked`, and a distroless single-binary copy (`COPY --from=ghcr.io/astral-sh/uv`) that ships zero installer tooling to runtime.
4. **Smaller CVE surface in production:** A `python -m venv` environment bundles `pip` inside `/opt/venv` unless explicitly uninstalled.

### Proper Installation, `PATH` & Cache Setup (When `pip` Is Unavoidable)
- **Shared pinned `base` stage:** `FROM python:3.13-slim-trixie@sha256:... AS base`.
- **Create an isolated venv at `/opt/venv` and put it on `PATH`:**
  ```dockerfile
  RUN python -m venv /opt/venv
  ENV PATH="/opt/venv/bin:$PATH" \
      PIP_DISABLE_PIP_VERSION_CHECK=1
  ```
- **Two-Step Dependency + Project Install:**
  ```dockerfile
  ARG TARGETARCH
  # Pass 1: third-party dependencies only (prefer hash-pinned requirements.txt)
  RUN --mount=type=cache,id=pip-${TARGETARCH:-amd64},target=/root/.cache/pip,sharing=locked \
      --mount=type=bind,source=requirements.txt,target=requirements.txt \
      pip install --require-hashes -r requirements.txt

  # Pass 2: install local package non-editably into /opt/venv + precompile bytecode
  COPY pyproject.toml README.md ./
  COPY src/ ./src/
  RUN --mount=type=cache,id=pip-${TARGETARCH:-amd64},target=/root/.cache/pip,sharing=locked \
      pip install --no-deps --no-build-isolation . \
   && python -m compileall -q /opt/venv \
   && pip uninstall -y pip setuptools wheel 2>/dev/null || true
  ```
- **Runtime stage:** `COPY --from=builder --link --chown=10001:10001 /opt/venv /opt/venv`, `ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1`, `tini`, `USER 10001:10001`, `urllib` `HEALTHCHECK`.

### Common Footguns
- **Setting `ENV PIP_NO_CACHE_DIR=1` alongside `--mount=type=cache,target=/root/.cache/pip`:** Silently disables pip's cache and leaves the BuildKit cache mount completely empty on every build! Only use `--no-cache-dir` when **not** using a cache mount (`DOCKER-021`).
- **Installing globally into `/usr/local` instead of `/opt/venv`:** Mixes project packages with base image packages and makes clean `COPY --from=builder` multi-stage separation fragile.
- **Running `pip install --upgrade pip` on every build:** Unnecessary network churn, breaks reproducibility, and adds layer bloat unless fixing a specific pip bug.
- **Unpinned `requirements.txt` (no exact versions or `--require-hashes`):** Transitive dependency releases silently break production builds weeks later with no code change.
- **Forgetting `PYTHONUNBUFFERED=1`:** Python buffers `stdout`/`stderr` when not attached to a TTY — crash logs and tracebacks vanish on `OOMKill` or `SIGKILL`.
- **Skipping `python -m compileall` with `--read-only` rootfs:** Runtime imports fail to write `.pyc` files and re-parse every `.py` module on every cold start.
- **Leaving `pip`/`setuptools`/`wheel` in `/opt/venv` in production:** Unnecessary attack surface and recurring Trivy CVEs for tools unused at runtime.
- **Installing `build-essential` / `-dev` headers in a single-stage `pip` image:** Balloons a ~120 MB image to 450–650 MB and leaves compilers in production.

---

## 3. Go

**Upstream references:** [Docker Go build guide](https://docs.docker.com/guides/golang/build-images/), [Go 1.25 container-aware GOMAXPROCS](https://go.dev/doc/go1.25).

### Proper Installation, Cross-Compilation & `PATH` Setup
- **Native cross-compilation — zero QEMU (`BUILDX-006`):**
  ```dockerfile
  FROM --platform=$BUILDPLATFORM golang:1.25-trixie@sha256:... AS builder
  ARG TARGETOS
  ARG TARGETARCH
  ```
- **Explicit cache paths:** Official `golang` images set `GOPATH=/go` (`GOMODCACHE=/go/pkg/mod`) and default `GOCACHE=/root/.cache/go-build`. Declaring `ENV GOMODCACHE=/go/pkg/mod GOCACHE=/root/.cache/go-build` keeps mount targets consistent even if `HOME`/`GOPATH` changes.
- **Runtime binary location:** Install to `/usr/local/bin/<app>` with `COPY --from=builder --link --chown=65532:65532`.

### Two-Step Cache-Mounted Build
```dockerfile
WORKDIR /src
ENV GOMODCACHE=/go/pkg/mod \
    GOCACHE=/root/.cache/go-build

# Pass 1: download modules only (module cache is arch-independent)
RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=bind,source=go.mod,target=go.mod \
    --mount=type=bind,source=go.sum,target=go.sum \
    go mod download

# Pass 2: compile static binary (scope go-build cache by TARGETOS-TARGETARCH; offline!)
COPY go.mod go.sum ./
COPY cmd/ ./cmd/
COPY internal/ ./internal/
RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=cache,id=gobuild-${TARGETOS:-linux}-${TARGETARCH:-amd64},target=/root/.cache/go-build,sharing=locked \
    --network=none \
    CGO_ENABLED=0 GOOS=${TARGETOS:-linux} GOARCH=${TARGETARCH:-amd64} \
    go build -trimpath -ldflags="-s -w" -o /out/app ./cmd/app
```

### Runtime Stage (`distroless/static:nonroot` vs. `scratch`) & Container Tuning
- **Default (`gcr.io/distroless/static-debian12:nonroot`):** ~2 MB, ships CA certs, `tzdata`, and UID/GID `65532:65532`.
- **`scratch` alternative:** Must explicitly `COPY --from=builder` `/etc/ssl/certs/ca-certificates.crt`, `/usr/share/zoneinfo` (or `import _ "time/tzdata"`), and minimal `/etc/passwd` + `/etc/group` (or numeric `USER 65532:65532`).
- **Go 1.25+ `GOMAXPROCS` & `GOMEMLIMIT`:** Go 1.25+ automatically tracks Linux cgroup CPU quotas dynamically (drop `uber-go/automaxprocs`, and do NOT hardcode `ENV GOMAXPROCS`). Set `GOMEMLIMIT` at **deploy time** (Compose/K8s, ~70–80% of container memory limit) to avoid OOMKills.
- **Zero-dep `HEALTHCHECK`:** Add a tiny `-healthcheck` flag to the Go binary (`CMD ["/usr/local/bin/app", "-healthcheck"]`).

### Common Footguns
- **Building without `FROM --platform=$BUILDPLATFORM`:** Multi-arch builds fall back to QEMU emulation — 10–30× slower than Go's native cross-compiler (`BUILDX-006`).
- **Forgetting `CGO_ENABLED=0`:** The binary dynamically links glibc and crashes inside `scratch` or `distroless/static` with the notoriously cryptic `exec /usr/local/bin/app: no such file or directory`.
- **Using `FROM scratch` without CA certificates or tzdata:** Every outbound HTTPS request fails with `x509: certificate signed by unknown authority`, and `time.LoadLocation("America/New_York")` fails at runtime.
- **Not scoping `/root/.cache/go-build` by `${TARGETOS}-${TARGETARCH}`:** Concurrent or alternating amd64/arm64 builds thrash the build cache (`DOCKER-017`).
- **Hardcoding `ENV GOMAXPROCS` in Go 1.25+ Dockerfiles:** Permanently disables Go 1.25+'s dynamic cgroup CPU quota tracking (breaks in-place vertical scaling and wrong-sizes containers across environments).
- **Omitting `GOMEMLIMIT` in memory-constrained containers:** Go's GC sizes heap growth against host RAM rather than cgroup limits, causing sudden `OOMKilled` crashes under burst load.
- **Writing `HEALTHCHECK CMD curl ...` on `distroless`/`scratch`:** Neither `curl` nor `/bin/sh` exists — the container stays permanently `unhealthy`.
- **Omitting `-trimpath` or copying `.git`:** Bakes local build paths into binaries (breaking reproducibility) or leaks repo history (`SEC-013`).

---

## 4. Node.js & TypeScript (`npm`, `pnpm`, Next.js Standalone)

**Upstream references:** [Docker Node guide](https://docs.docker.com/guides/nodejs/containerize/), [pnpm Docker guide](https://pnpm.io/docker), [Next.js Docker deployment](https://nextjs.org/docs/app/getting-started/deploying#docker).

### Proper Installation & `PATH` Setup (Critical 2025/2026 Corepack Update)
- **`npm`:** Bundled with `node:<ver>-trixie-slim`; cache mount target `/root/.npm`.
- **`pnpm` — Corepack Removed in Node.js 25+:**
  - `RUN corepack enable` fails on `node:25+`.
  - **Portable pattern (works on Node 22, 24, 25+):** Install a pinned `pnpm` version in the **builder stage only**, with explicit `PNPM_HOME` on `PATH` and explicit store directory matching the cache mount:
    ```dockerfile
    ENV PNPM_HOME="/pnpm" \
        PATH="/pnpm:$PATH" \
        npm_config_store_dir="/pnpm/store"
    RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm,sharing=locked \
        npm install -g pnpm@10.x.y
    ```
  - Never ship `pnpm` (or `corepack`) in the final runtime stage — production runs `node` directly.
- **TypeScript:** Compile to `dist/` in `builder` (`tsc` / `tsup` / `esbuild`) so dev-only TypeScript tooling never ships to runtime.

### Parallel Multi-Stage Pattern (`npm` & `pnpm`)
Structure `build` and `deps-prod` as **independent sibling stages** from `base` so BuildKit executes them **concurrently**:
- **`npm`:**
  - `build`: bind-mount `package.json` + `package-lock.json` → `RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm,sharing=locked npm ci --no-audit --no-fund` (with `NODE_ENV` *unset*) → copy `tsconfig.json` + `src/` → `RUN npm run build`.
  - `deps-prod` (parallel): bind-mount `package.json` + `package-lock.json` → `RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm,sharing=locked npm ci --omit=dev --no-audit --no-fund`.
- **`pnpm`:**
  - With cache mount: `--mount=type=cache,id=pnpm-${TARGETARCH:-amd64},target=/pnpm/store,sharing=locked` + `pnpm install --frozen-lockfile`.
  - Monorepo prod extraction: `pnpm deploy --filter=<app> --prod /prod/app` (resolves workspace symlinks into a clean standalone dir).
  - Layer-cache fallback (no BuildKit cache mount): `COPY pnpm-lock.yaml ./` → `RUN pnpm fetch --prod` → `COPY package.json ./` → `RUN pnpm install --frozen-lockfile --offline --prod`.
  - Monorepo manifests: `COPY --parents packages/*/package.json ./` (`DOCKER-031`).

### Runtime Hardening, PID 1 & Next.js Standalone
- Set `ENV NODE_ENV=production` in `final` only.
- Invoke `node` directly behind `tini`: `ENTRYPOINT ["/usr/bin/tini", "--"]` + `CMD ["node", "dist/index.js"]`.
- Zero-dep `HEALTHCHECK`: `CMD ["node", "-e", "fetch('http://127.0.0.1:3000/healthz').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"]`.
- **Next.js `output: "standalone"`:** 3 stages (`deps` → `builder` with `NEXT_TELEMETRY_DISABLED=1` and optional `--mount=type=cache,target=/app/.next/cache` → `runner` copying `public/`, `.next/standalone`, `.next/static` with `--chown`), `ENV HOSTNAME="0.0.0.0" PORT=3000 NODE_ENV=production`, `CMD ["node", "server.js"]`.

### Common Footguns
- **Setting `ENV NODE_ENV=production` in `base` or `builder`:** Causes `npm ci` / `pnpm install` to silently skip `devDependencies` (`typescript`, `vite`, `@types/*`), breaking the build step! Set it in `final` only.
- **Running `CMD ["npm", "start"]` or `CMD ["pnpm", "start"]` as PID 1:** Swallows `SIGTERM` (10-second `SIGKILL` delays, dropped requests), wastes ~50 MB RAM, and keeps package managers in production.
- **Using `npm install` instead of `npm ci` (or deprecated `--only=production`):** `npm install` can silently drift from `package-lock.json`; use `npm ci --omit=dev`.
- **Relying on `RUN corepack enable` on Node.js 25+:** Corepack is no longer bundled in Node 25+ and fails immediately.
- **Mismatched `pnpm` store directory vs. cache mount target:** Mounting `target=/pnpm/store` without configuring `npm_config_store_dir=/pnpm/store` (or `pnpm config set store-dir /pnpm/store`) makes pnpm write to `/root/.local/share/pnpm/store`, silently bypassing the cache mount!
- **Shipping `devDependencies`, `src/`, and `tsconfig.json` into `final`:** Inflates a ~150 MB runtime image to 800 MB–1.5 GB and multiplies CVE count.
- **Mismatched OS/libc/OpenSSL between builder and runtime stages:** Building native addons (`sharp`, `better-sqlite3`, `bcrypt`) or Prisma query engines on Debian (`-trixie-slim`) and copying `node_modules` into Alpine (`musl`) or a different Debian major crashes at runtime.
- **Missing `node_modules` in `.dockerignore`:** Ships host-arch native addons into the build context (`SEC-011`).
- **Omitting `tini` when Node spawns child processes:** Modern Node handles `SIGTERM`, but does **not** reap zombie children (`DOCKER-006`).
- **Next.js standalone footguns:**
  - Forgetting `ENV HOSTNAME="0.0.0.0"` → binds `127.0.0.1` and refuses all external container traffic.
  - Copying `.next/standalone` without `.next/static` and `public/` → pages render with 404s for all JS/CSS/images.
  - Putting secrets in `NEXT_PUBLIC_*` build `ARG`s → leaked into client JS bundles AND image provenance.

---

## 5. Bun

**Upstream references:** [Bun Docker guide](https://bun.sh/guides/ecosystem/docker), `oven/bun` official images.

### Proper Installation, Tags & `PATH` Setup
- **Official tags (always pin by digest):**
  - `oven/bun:<ver>-debian` (full Debian/glibc — builder stages needing native C build tools).
  - `oven/bun:<ver>-slim` (Debian slim/glibc — default slim runtime).
  - `oven/bun:<ver>-distroless` (hardened glibc distroless runtime — zero shell/apt).
  - `oven/bun:<ver>-alpine` (musl — only when native deps are musl-safe).
- `bun` is pre-installed on `PATH` (`/usr/local/bin/bun`); official images ship non-root user `bun` (`1000:1000`).
- **Lockfile:** Bun 1.2+ defaults to text `bun.lock` (legacy binary was `bun.lockb`). Always pass `--frozen-lockfile`.

### Two-Stage Parallel Install & Cache Mounts
- **Cache target:** `/root/.bun/install/cache` (controlled by `BUN_INSTALL_CACHE_DIR`).
- **Parallel stages:** `deps-prod` (`bun install --frozen-lockfile --production`) and `build` (`bun install --frozen-lockfile` → `bun test` → `bun build`) run concurrently, feeding `final` (`oven/bun:<ver>-slim` or `-distroless`) with `COPY --from=... --link --chown=1000:1000`, `USER 1000:1000`, `ENTRYPOINT ["bun", "dist/index.js"]`, and `bun -e "fetch(...)"` `HEALTHCHECK`.
- **`bun build --compile`:** Emits a single standalone executable; pair Debian-compiled binaries with `gcr.io/distroless/base-debian12:nonroot` (glibc).

### Common Footguns
- **Misplaced `--mount` syntax (`RUN cd /temp && --mount=type=cache,...`):** `--mount` MUST immediately follow `RUN` before any command — placing it after `&&` is a Dockerfile syntax error! Use `WORKDIR` instead of `cd` (`DOCKER-012`).
- **Copying a glibc `bun build --compile` binary into `alpine` or `scratch`:** Bun's compiled executable dynamically links glibc by default and crashes with `not found` on musl/`scratch`. Use `distroless/base-debian12:nonroot` (or compile explicitly with `--target=bun-linux-musl-x64`/`aarch64` for Alpine).
- **Mounting `/root/.bun/install/cache` after `USER bun` (`1000:1000`):** Without `uid=1000,gid=1000` and matching `BUN_INSTALL_CACHE_DIR`, non-root `bun install` gets `EACCES` or misses the cache (`DOCKER-009`).
- **Copying legacy `bun.lockb` on Bun 1.2+ projects:** Bun 1.2+ generates text `bun.lock`; referencing `bun.lockb` fails the build or silently skips lockfile pinning.
- **Running `CMD ["bun", "run", "start"]` as PID 1:** Unnecessary `package.json` script wrapper; invoke `ENTRYPOINT ["bun", "dist/index.js"]` directly.

---

## 6. Rust

**Upstream references:** [Docker Rust guide](https://docs.docker.com/guides/rust/build-images/), [`cargo-chef`](https://github.com/LukeMathWalker/cargo-chef).

### Proper Installation & `PATH` Setup
- **Use `lukemathwalker/cargo-chef:<ver>-rust-<ver>-slim-trixie@sha256:...` as the shared `chef` base** so `planner` and `builder` share the exact `rustc`/`cargo` version and prebuilt `cargo-chef`.
- Official Rust images set `CARGO_HOME=/usr/local/cargo` and put `/usr/local/cargo/bin` on `PATH`.
- Always pass `--locked` to `cargo build --release --locked`.

### Caching Architecture: The Crucial `cargo-chef` + `target/` Trade-Off
1. **Mode A — Persistent Builders (Local / Depot / Self-Hosted Runners):** Mount `/usr/local/cargo/registry`, `/usr/local/cargo/git`, **and** `/app/target` across *both* `cargo chef cook` and `cargo build`, AND copy the compiled binary out of `/app/target/release/` inside the **same `RUN`** (`&& cp /app/target/release/app /usr/local/bin/app`).
2. **Mode B — Ephemeral CI Runners (`type=gha,mode=max` / Registry Cache):** Omit the `/app/target` cache mount (keep registry/git cache mounts or layer cache) so `cargo chef cook` commits compiled dependencies into a normal Docker layer that `--cache-to type=gha,mode=max` actually exports and restores across fresh runners (`DOCKER-009`).

### Runtime Stage & Stripping
- **Default:** `gcr.io/distroless/cc-debian12:nonroot@sha256:...` (~20–25 MB; ships glibc + `libgcc_s` + CA certs + `tzdata` + `USER 65532:65532`).
- **Static `musl` alternative (`--target x86_64-unknown-linux-musl`):** Allows `distroless/static:nonroot` or `scratch`, paired with a custom global allocator (`mimalloc` or `tikv-jemallocator`).
- **Stripping:** Enable `strip = true` in `Cargo.toml` `[profile.release]`.

### Common Footguns
- **Naive `COPY . .` + `cargo build --release` without `cargo-chef`:** Every 1-line `.rs` change recompiles the entire dependency tree (5–15 minutes per rebuild).
- **Mounting `/app/target` on `cargo chef cook` but not `cargo build`:** `cargo build` sees an empty `target/` directory and recompiles all dependencies from scratch.
- **Copying the binary from `/app/target/release/app` in a *later* `RUN` or `COPY --from=builder` when `/app/target` is a cache mount:** The cache mount disappears the instant `RUN` finishes → `No such file or directory`! Always `&& cp /app/target/release/app /usr/local/bin/app` inside the same `RUN`.
- **Mounting `/app/target` on ephemeral GitHub Actions runners expecting `type=gha` to save it:** `type=gha` does NOT export BuildKit cache mounts (`DOCKER-009`) — every CI build runs cold unless you leave `/app/target` in a normal `cargo chef cook` layer or use `buildkit-cache-dance`.
- **Running `RUN cargo install cargo-chef` in the Dockerfile:** Compiles `cargo-chef` from source on every cold build (2–4 wasted minutes); use the pinned `lukemathwalker/cargo-chef` image instead.
- **Copying a default glibc Rust binary into `distroless/static` or `scratch`:** Missing glibc/`libgcc_s.so` → immediate startup crash. Use `distroless/cc-debian12:nonroot` for glibc builds.
- **Static `musl` builds with musl's default allocator on multithreaded servers:** Severe `malloc` lock contention causes dramatic latency spikes — pair musl builds with `mimalloc` or `tikv-jemallocator`.
- **Forgetting `--locked` on `cargo build --release --locked`:** Allows Cargo to silently update `Cargo.lock` inside the container build.
- **Shipping unstripped release binaries:** Leaving debug symbols makes Rust binaries 3–5× larger than necessary (`strip = true` in `[profile.release]`).

---

## 7. React / Vite Static SPA

**Upstream references:** [`nginxinc/nginx-unprivileged`](https://github.com/nginxinc/docker-nginx-unprivileged), `COMPOSE-014`, `SEC-031`.

### Proper Build & Runtime Pattern
- **Builder stage:** Node or Bun with cache mounts + bind-mounted lockfile → `npm run build` / `bun run build` producing `dist/`. Declare `ARG VITE_*` immediately before `npm run build` (after `npm ci`).
- **Final stage:** `FROM nginxinc/nginx-unprivileged:<ver>-alpine@sha256:...` (`UID 101:101`, port `8080`), `COPY --from=builder --link --chown=101:101 /app/dist /usr/share/nginx/html`, custom `default.conf` with SPA `try_files`, `/assets/` `immutable` + `index.html` `no-cache`, local `/__healthz`, `/tmp` temp paths for `--read-only` rootfs, `STOPSIGNAL SIGQUIT`, and busybox `wget` `HEALTHCHECK`.

### Common Footguns
- **Serving production SPAs with `vite preview`, `npx serve`, or a Node server:** Ships a 200–400 MB Node runtime with unnecessary CVE surface instead of a ~20 MB static server.
- **Passing secrets in `ARG VITE_*` / `NEXT_PUBLIC_*`:** Inlined verbatim into public client-side JS bundles AND recorded in image history/provenance (`DOCKER-010`, `BUILDX-008`). Only truly public values belong in `VITE_*`.
- **Declaring `ARG VITE_*` *before* `npm ci`:** Changing a public API URL busts the entire `node_modules` dependency layer! Put build-time `ARG`s right before `RUN npm run build`.
- **Using stock `nginx` instead of `nginxinc/nginx-unprivileged`:** Starts as root and binds port 80, failing Kubernetes `runAsNonRoot` and `DOCKER-005`.
- **Missing `try_files $uri $uri/ /index.html;`:** Deep-linking or refreshing `/settings/profile` returns an Nginx 404.
- **Caching `index.html` with `immutable` / long `max-age`:** Browsers keep requesting old hashed JS filenames deleted in the latest deploy → blank white screen! Set `Cache-Control: no-cache` on `index.html` and `public, max-age=31536000, immutable` only on content-hashed `/assets/`.
- **Omitting `STOPSIGNAL SIGQUIT`:** Default `SIGTERM` terminates Nginx workers immediately, dropping in-flight client requests instead of draining gracefully.
- **Enabling `read_only: true` without `/tmp` temp paths + `tmpfs` mounts:** Nginx fails immediately on startup trying to write to `/var/cache/nginx` or `/var/run/nginx.pid`.
- **Healthcheck hitting a proxied API path instead of local `location = /__healthz`:** Backend slowness causes Docker/K8s to restart the frontend Nginx container (`COMPOSE-014`).

---

## 8. Polyglot Full-Stack (Parallel BuildKit DAG)

### Proper Pattern
- Put `frontend-builder` (Node/Bun + Vite) and `backend-builder` (Python+uv or Go) as **independent sibling `FROM` stages** so BuildKit runs them concurrently.
- Assemble static assets from `frontend-builder` and backend binary/venv from `backend-builder` into a single minimal `final` stage with `COPY --from=... --link --chown=<uid>:<gid>`.

### Common Footguns
- **Linearizing both toolchains in one stage (e.g., installing Node inside a Python/Go image):** Eliminates BuildKit parallel execution, ruins cache separation, and risks leaking Node/npm into production.
- **Running broad `COPY . .` in both `frontend-builder` and `backend-builder`:** Every backend edit invalidates `frontend-builder` and every React component tweak invalidates `backend-builder`! Always copy narrow subtrees (`COPY frontend/ ./` vs `COPY backend/ ./`).
- **Copying frontend assets *before* backend dependency install:** Frontend changes bust the backend's dependency-install cache layer; keep frontend `COPY --from=frontend-builder` in the final assembly stage only.
