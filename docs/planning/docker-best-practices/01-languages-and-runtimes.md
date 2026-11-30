# Part 1: Languages & Runtimes

Exhaustive tiering of programming languages and runtimes for Docker image best practices, rules, and examples.

---

## Tier 1 — Core (Recommended: INCLUDE — dedicated rules + standalone example each)

### 1. Python (`uv` primary, optional plain `pip`)
- **Recommendation:** **Include** (`uv` as primary with two examples: pure Python and native C-extension `apt` build; optional concise `pip` example/rules for legacy repos).
- **Why:** Python is one of the highest-footgun container ecosystems (editable installs leaking source, missing bytecode compilation, uncached wheels, broken `venv` symlinks across stages, accidentally shipping compilers). `uv-python.md` already has `UV-001`–`UV-012`, so pairing it with complete gold-standard Dockerfiles and closing remaining gaps (e.g., not running `uv run` as prod PID 1, `PYTHONUNBUFFERED=1`, `PYTHONDONTWRITEBYTECODE=1`) gives immediate value.
- **Key patterns to cover:**
  - `COPY --from=ghcr.io/astral-sh/uv:<ver>@sha256:<digest> /uv /uvx /bin/` (or per-`RUN --mount=from=...` for single-stage).
  - Shared `FROM python:3.13-slim-trixie@sha256:... AS base` so builder and final share the exact interpreter path.
  - Two-pass sync: bind-mount `pyproject.toml` + `uv.lock` with `--mount=type=cache,id=uv-${TARGETARCH}` + `UV_LINK_MODE=copy`, `UV_COMPILE_BYTECODE=1`, `UV_PYTHON_DOWNLOADS=0`, `UV_NO_DEV=1`, `--no-editable`.
  - Final stage copies only `/app/.venv` with `COPY --from=builder --chown=10001:10001`, puts `/app/.venv/bin` on `PATH`, runs the entrypoint directly (not via `uv run`), with `tini` and `urllib`-based `HEALTHCHECK`.
  - Native-deps variant: `apt` build `-dev` headers + `gcc` in builder (`docker-clean` removed + cache mount) vs only runtime `.so` libraries in final stage.

### 2. Go
- **Recommendation:** **Include** (new `references/go.md` with `GO-*` rules + `go.Dockerfile`).
- **Why:** Go has one of the cleanest, fastest, and smallest container build stories when done right, yet real-world Go Dockerfiles constantly fall back to QEMU emulation, ship the entire 800 MB `golang` image, or forget CA certs in `scratch`.
- **Key patterns to cover:**
  - Native cross-compilation without QEMU: `FROM --platform=$BUILDPLATFORM golang:... AS builder` + `ARG TARGETOS TARGETARCH` + `GOOS=$TARGETOS GOARCH=$TARGETARCH go build`.
  - Dual BuildKit cache mounts: `--mount=type=cache,target=/go/pkg/mod` and `--mount=type=cache,target=/root/.cache/go-build`.
  - Bind-mount `go.mod` and `go.sum` for `go mod download` before copying source.
  - Static binary flags: `CGO_ENABLED=0`, `-trimpath`, `-ldflags="-s -w"` (noting stack-trace/profiler trade-offs).
  - Final stage: `gcr.io/distroless/static-debian12:nonroot` (default, ships certs/tzdata/nonroot) vs `scratch` (explicitly copying `ca-certificates.crt`, `/usr/share/zoneinfo`, and minimal `/etc/passwd`).
  - Container-aware `GOMAXPROCS` (built-in since Go 1.25; `automaxprocs` for older floors).
  - Self-contained healthcheck flag (e.g. `CMD ["/app/server", "-healthcheck"]`) since `scratch`/distroless has no shell or `curl`.

### 3. Node.js & TypeScript (Backend / SSR)
- **Recommendation:** **Include** (new `references/node-js.md` with `NODE-*` rules + `node-ts-npm.Dockerfile`, optional `pnpm` & Next.js examples).
- **Why:** Node/TS containers are notorious for 1 GB+ images (shipping `devDependencies`, `tsc`, TypeScript source, and `.npm` caches), broken graceful shutdown (`npm start` swallowing `SIGTERM`), and native addon ABI mismatches.
- **Key patterns to cover:**
  - Multi-stage separation: `deps` / `builder` (full `devDependencies` + `tsc`/bundler) → `prod-deps` (`npm ci --omit=dev` or `pnpm deploy --prod`) → `final` (`node:22-slim` or `distroless/nodejs22:nonroot`).
  - Cache mounts per package manager (`/root/.npm`, `/pnpm/store`) + bind-mounting `package.json` and lockfile.
  - `ENV NODE_ENV=production` in the final stage (and never during the dev-dependency install pass, or `npm ci` silently skips `devDependencies`!).
  - Never run `npm start` / `pnpm start` / `yarn start` as PID 1; invoke `ENTRYPOINT ["/usr/bin/tini", "--", "node", "dist/index.js"]` directly.
  - Built-in `node` `HEALTHCHECK` using global `fetch()` (no `curl`).
  - TypeScript specifics: compiled `dist/` vs Node 22.6+/24 native type-stripping (`--experimental-strip-types` / default in Node 24) trade-offs.
  - Native addons (`sharp`, `better-sqlite3`, Prisma engines): match libc/OpenSSL between builder and runtime stages.

### 4. Rust
- **Recommendation:** **Include** (new `references/rust.md` with `RUST-*` rules + `rust.Dockerfile`).
- **Why:** Without Docker-specific dependency caching, every 1-line Rust edit recompiles the entire dependency graph (5–15 minutes per build) and leaves multi-GB `target/` directories inside layers.
- **Key patterns to cover:**
  - `cargo-chef` multi-stage recipe pattern (`planner` → `cacher` → `builder` → `runtime`), or dummy `src/main.rs` fallback when avoiding extra images.
  - BuildKit cache mounts for `/usr/local/cargo/registry`, `/usr/local/cargo/git`, and `target/` — critically, **copying the compiled binary out of `target/release/` before the `RUN` ends** (since cache mounts vanish after `RUN`).
  - `--locked` flag on `cargo build --release --locked` to prevent lockfile drift.
  - Runtime base: `gcr.io/distroless/cc-debian12:nonroot` (glibc + `libgcc`, easiest default) vs `musl` static build → `scratch`/`distroless/static:nonroot` (noting musl allocator performance — consider `mimalloc`/`jemalloc` under musl!).
  - Stripping symbols (`strip = true` in `Cargo.toml` `[profile.release]` or `strip` command).

---

## Tier 2 — High-Value Modern Web & Polyglot (Recommended: INCLUDE selectively)

### 5. Bun (JS/TS Runtime & Package Manager)
- **Recommendation:** **Include** (rules inside `references/node-js.md` + standalone `bun-ts.Dockerfile`).
- **Why:** Growing rapidly as a drop-in Node/TS alternative with distinct Docker rules: different cache path, different lockfile flags (`bun.lock` text lockfile since Bun 1.2), and single-binary compilation option.
- **Key patterns to cover:**
  - `oven/bun:<ver>-slim` (pinned by digest) for runtime; `bun install --frozen-lockfile --production` with `--mount=type=cache,target=/root/.bun/install/cache`.
  - Two-pass install: prod deps stage + build/typecheck stage → copy only `node_modules` (prod) + `dist/` (or source when running TS directly on Bun).
  - `bun build --compile` single-executable option (note: requires glibc/libstdc++ or musl variant; cannot blindly drop into `scratch` without static musl build).
  - `USER bun` (or numeric `10001:10001`) + built-in `bun -e "fetch(...)"` `HEALTHCHECK`.

### 6. React / Static Frontend SPAs (Vite, Astro static, SvelteKit static, CRA)
- **Recommendation:** **Include** (rules in `references/node-js.md` + `react-spa-nginx.Dockerfile`).
- **Why:** One of the most common mistakes in production is serving a built React SPA via `vite preview`, `npx serve`, or a full Node runtime (200–400 MB) instead of a ~20 MB unprivileged static server.
- **Key patterns to cover:**
  - Builder stage runs `npm ci` / `bun install` + `npm run build` producing `dist/`.
  - Public build-time config (`ARG VITE_API_URL`) with explicit warning: **never pass secrets into `VITE_*` / `NEXT_PUBLIC_*`** (they are baked into client JS bundles AND image build provenance!).
  - Runtime stage: `nginxinc/nginx-unprivileged` (runs as non-root UID 101 on port 8080), custom `nginx.conf` with SPA `try_files $uri $uri/ /index.html`, immutable cache headers on hashed `/assets/`, `no-cache` on `index.html`, local `/__healthz` (`COMPOSE-014`), `STOPSIGNAL SIGQUIT`, and read-only rootfs tmpfs notes.

### 7. Polyglot / Full-Stack (Frontend + Backend in One Image)
- **Recommendation:** **Include** (standalone `polyglot.Dockerfile`).
- **Why:** Demonstrates BuildKit's **parallel multi-stage DAG**: `frontend-builder` (Node/Bun + Vite) and `backend-builder` (Python/uv or Go) run simultaneously, and one minimal runtime stage assembles both without shipping Node or build tools into production.

---

## Tier 3 — Enterprise & Specialized (Recommended: DEFER to v2 unless actively used)

| Language / Runtime | Recommendation | Why |
|---|---|---|
| **Java / Kotlin (JVM — Gradle / Maven)** | **Defer to v2** | Rich domain of its own (`jlink` custom JREs, Spring Boot layered JARs / AppCDS, disabling Gradle daemon, `JAVA_TOOL_OPTIONS` container heap ergonomics, Temurin vs distroless/java). High effort unless JVM is in active use. |
| **.NET / C#** | **Defer to v2** | `mcr.microsoft.com/dotnet/aspnet:*-chiseled` + `dotnet publish` / Native AOT is clean, but isolated to the .NET ecosystem. |
| **C / C++ (CMake / Meson / Make)** | **Defer standalone; cover via `apt` native deps** | Most teams hit C/C++ as native Python/Node/Rust extensions (`libpq`, `pillow`, `sharp`). Separating `-dev` headers in builder from runtime `.so` libs covers ~90% of real need. |
| **PHP (Laravel / Symfony / FrankenPHP)** | **Defer to v2** | Separate specialty (FrankenPHP vs PHP-FPM + Nginx, OPcache tuning, Composer cache mounts, `docker-php-ext-install`). |
| **Ruby (Bundler / Rails)** | **Defer to v2** | Bundler cache mounts, `jemalloc`, Bootsnap precompile, YJIT — great if running Rails, low ROI otherwise. |
| **Elixir / Erlang (BEAM)** | **Defer to v2** | `mix release` multi-stage is clean, but niche frequency. |
| **GPU / ML / CUDA (PyTorch, vLLM, TensorRT)** | **Defer to v2** *(optional short callout in Python+uv)* | Huge specialized area: `nvidia/cuda` devel vs runtime stages, driver compatibility matrix, `uv` PyTorch CUDA index URLs, avoiding multi-GB weights in image layers. Better as its own focused module/reference later. |

---

## Quick Decision Checklist (Part 1)

- [x] Python + `uv` (Tier 1)
- [x] Plain Python + `pip` (include standalone example, or rules-only?)
- [x] Go (Tier 1)
- [x] Node.js + TypeScript (Tier 1)
- [x] Rust (Tier 1)
- [x] Bun (Tier 2)
- [x] React / Vite Static SPA (Tier 2)
- [x] Polyglot Frontend + Backend (Tier 2 — prefer **React + Python/uv**, **React + Go**, or **both**?)
- [ ] Any Tier 3 languages you want promoted now?

# My Review
for languages and runtimes, I agree with your quick decision checklist of all of tier 1 + tier 2, but include the plain python + pip, but heavily explain that using uv is encouraged.

For each of these, do research on the absolute proper and optimized way to install everything and put everything on path properly and make use of caches (ex: like the uv two step install of deps)
