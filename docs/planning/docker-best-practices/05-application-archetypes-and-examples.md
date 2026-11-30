# Part 5: Application Archetypes & Proposed Example Roster

Exhaustive tiering of container application shapes and the exact standalone examples proposed for `skills/containers-best-practices/examples/`.

---

## Application Archetypes — Tiers

### Tier 1 — Core Archetypes (Recommended: INCLUDE as standalone examples)

1. **Stateless HTTP API / Backend Service**
   - *Covered by:* `python-uv.Dockerfile`, `go.Dockerfile`, `node-ts-npm.Dockerfile`, `bun-ts.Dockerfile`, `rust.Dockerfile`.
   - *Why:* Covers ~80% of production services, each demonstrating its language's idiomatic multi-stage build, cache mounts, non-root runtime, signal handling, and zero-dependency `HEALTHCHECK`.
2. **Native C-Extension Backend Service**
   - *Covered by:* `python-uv-native.Dockerfile`.
   - *Why:* Dedicated showcase of `apt` `docker-clean` removal + `Keep-Downloaded-Packages` + `--mount=type=cache` + `--no-install-recommends` + splitting `-dev` build headers in `builder` from runtime `.so` libs in `final`.
3. **Static Frontend SPA (React / Vite)**
   - *Covered by:* `react-spa-nginx.Dockerfile` (+ minimal inline/companion `nginx.conf` snippet).
   - *Why:* Demonstrates Vite build → `nginxinc/nginx-unprivileged`, SPA fallback routing, cache headers, local `/__healthz`, `STOPSIGNAL SIGQUIT`, `--read-only` readiness, and the `VITE_*` non-secret warning.
4. **Full-Stack Polyglot Service (Frontend + Backend)**
   - *Covered by:* `polyglot.Dockerfile`.
   - *Why:* Demonstrates BuildKit **parallel multi-stage DAG** (`frontend-builder` and `backend-builder` executing concurrently) assembling compiled static assets + backend into a single minimal runtime image.
5. **Dev / CLI Toolbox & Multi-Target (`dev` / `prod`) Image**
   - *Covered by:* `cli-tools.Dockerfile`.
   - *Why:* Demonstrates `uv tool install` + `UV_TOOL_BIN_DIR=/usr/local/bin`, `COPY --from` distroless/official CLI images, `ADD --checksum=sha256:...`, and `--target dev` vs `--target prod` sharing a pinned `base` stage.

### Tier 2 — High-Value Archetypes (Recommended: INCLUDE selectively or as reference sections)

6. **SSR / Meta-Framework Web App (Next.js `output: "standalone"`)**
   - *Recommendation:* **Include** (either as `nextjs-standalone.Dockerfile` or a complete recipe in `references/node-js.md`).
   - *Why:* Next.js SSR has a unique 3-stage layout (`deps` → `builder` → `runner`) copying `.next/standalone`, `.next/static`, and `public/` with `--chown`, setting `HOSTNAME=0.0.0.0` and `NEXT_TELEMETRY_DISABLED=1`. Very high real-world hit rate.
7. **pnpm TypeScript / Monorepo Service**
   - *Recommendation:* **Include** (either as `node-ts-pnpm.Dockerfile` or a full section in `references/node-js.md`).
   - *Why:* `pnpm fetch` + `--mount=type=cache,target=/pnpm/store` + `COPY --parents` + `pnpm deploy --prod` is the cleanest Node monorepo pattern in Docker.
8. **Legacy Python (`pip` + `venv` + `requirements.txt`)**
   - *Recommendation:* **Optional standalone `python-pip.Dockerfile` (or concise section in `references/`).**
   - *Why:* Covers older repos that haven't migrated to `uv` yet (`python -m venv /opt/venv`, `/root/.cache/pip` cache mount, `--require-hashes`, clean copy to slim runtime).
9. **Background Worker / Queue Consumer & Migration Init Jobs**
   - *Recommendation:* **Cover in `examples/README.md` (short section, no separate Dockerfile needed).**
   - *Why:* Build stages are identical to the API image; differences are runtime-only (no `EXPOSE`, `stop_grace_period` per `COMPOSE-042`, `healthcheck: disable` for one-shot migrations).

### Tier 3 — Specialized Archetypes (Recommended: DEFER to v2)

| Archetype | Recommendation | Why |
|---|---|---|
| **Headless Browser (Playwright / Puppeteer)** | **Defer to v2** | Own ecosystem: image tag must match `playwright` package version exactly, `/dev/shm` sizing, Chromium non-root sandbox flags. |
| **GPU / ML Inference (CUDA / PyTorch / vLLM)** | **Defer to v2** | Specialized CUDA devel vs runtime stages, PyTorch wheel indices, externalized model weights. |
| **Media / Document Pipelines (FFmpeg / LibreOffice / LaTeX)** | **Defer to v2** | Very app-specific binary/font bundling. |
| **WASM / WASI Containers** | **Defer to v2** | Emerging runtime niche (`scratch` + `.wasm`). |

---

## Proposed Standalone Examples Roster (`skills/containers-best-practices/examples/`)

| File | Tier | Primary Techniques Demonstrated |
|---|---|---|
| `.dockerignore` | Tier 1 (Core) | Annotated denylist baseline (`SEC-001`, `SEC-011`, `SEC-013`, `SEC-015`); allowlist variant documented in `README.md` |
| `README.md` | Tier 1 (Core) | Example selection matrix, cache mount target cheatsheet, allowlist `.dockerignore`, worker/migration notes, OCI label + reproducible build appendix |
| `python-uv.Dockerfile` | Tier 1 (Core) | Distroless `uv` binary copy, shared `base` stage, two-pass bind-mount sync, `uv` cache mount + `${TARGETARCH}`, `UV_LINK_MODE=copy`, `UV_COMPILE_BYTECODE=1`, `--no-editable`, `COPY --link --chown`, `tini`, `USER 10001:10001`, `urllib` `HEALTHCHECK` |
| `python-uv-native.Dockerfile` | Tier 1 (Core) | Everything above + `apt` `docker-clean` removal + `Keep-Downloaded-Packages` + locked `apt` cache mounts + `--no-install-recommends` + builder `-dev` headers vs runtime `.so` libs |
| `go.Dockerfile` | Tier 1 (Core) | `FROM --platform=$BUILDPLATFORM` native cross-compile (`GOOS`/`GOARCH`), bind-mounted `go.mod`/`go.sum`, `/go/pkg/mod` + `/root/.cache/go-build` cache mounts, `CGO_ENABLED=0`, `-trimpath -ldflags="-s -w"`, `distroless/static:nonroot` (with `scratch` certs/tzdata/passwd comments) |
| `node-ts-npm.Dockerfile` | Tier 1 (Core) | 3-stage TS build (`deps`/`build` → `prod-deps` → `final`), `/root/.npm` cache mount, `npm ci --omit=dev`, `NODE_ENV=production` in final only, `COPY --chown=10001:10001`, `tini` + direct `node dist/index.js` (no `npm start`), `node` `fetch` `HEALTHCHECK` |
| `bun-ts.Dockerfile` | Tier 1 (Core) | `oven/bun:*-slim`, `/root/.bun/install/cache` mount, `bun install --frozen-lockfile --production`, non-root `USER`, `bun` `fetch` `HEALTHCHECK`, plus `bun build --compile` notes |
| `react-spa-nginx.Dockerfile` | Tier 1 (Core) | Vite/React build stage, `VITE_*` non-secret warning, `nginxinc/nginx-unprivileged` (UID 101, port 8080), SPA fallback + `/__healthz`, `STOPSIGNAL SIGQUIT`, `--read-only` rootfs compatibility |
| `rust.Dockerfile` | Tier 1 (Core) | `cargo-chef` (`planner` → `cacher` → `builder` → `final`), cache mounts for cargo registry/git/`target/` (copying binary out before `RUN` ends), `--locked`, `distroless/cc:nonroot` (with musl/`scratch` note) |
| `polyglot.Dockerfile` | Tier 1 (Core) | Parallel BuildKit DAG: concurrent `frontend` (React/Vite) + `backend` (Go or Python/uv) stages merged into one minimal non-root final image |
| `cli-tools.Dockerfile` | Tier 1 (Core) | `uv tool install` + `UV_TOOL_BIN_DIR=/usr/local/bin`, `COPY --from` distroless/official tool images, `ADD --checksum=sha256:...`, multi-target `base` → `dev` / `prod` |
| `node-ts-pnpm.Dockerfile` | Tier 2 (Optional) | `corepack` + `PNPM_HOME`, `/pnpm/store` cache mount, `pnpm fetch` + `--offline`, `COPY --parents` + `pnpm deploy --prod` for monorepos |
| `nextjs-standalone.Dockerfile` | Tier 2 (Optional) | Next.js `output: "standalone"` 3-stage copy (`.next/standalone`, `.next/static`, `public/`), `HOSTNAME=0.0.0.0`, non-root `USER` |
| `python-pip.Dockerfile` | Tier 2 (Optional) | Legacy `pip` + `/opt/venv` + `/root/.cache/pip` cache mount + `--require-hashes` → slim runtime |

---

## Open Decisions to Finalize

1. **Optional Tier 2 standalone examples** — which of these do you want as standalone `.Dockerfile` files vs sections inside `references/*.md`?
   - [ ] `node-ts-pnpm.Dockerfile`
   - [ ] `nextjs-standalone.Dockerfile`
   - [ ] `python-pip.Dockerfile`
2. **`polyglot.Dockerfile` pairing:**
   - [ ] React/Vite + Python (`uv` / FastAPI)
   - [ ] React/Vite + Go
   - [x] Both (e.g., `polyglot-python-react.Dockerfile` and `polyglot-go-react.Dockerfile`)
3. **Digest pins (`@sha256:...`) in standalone examples:**
   - [x] **Real live-resolved multi-arch digests** (examples pass `docker buildx build --check` and live smoke builds immediately; kept fresh by Renovate / `rules-sweep`).
   - [ ] **Placeholders** (`@sha256:<digest>` — never look stale, but require substituting real digests before running a live build).
4. **Live verification depth:**
   - [x] `docker buildx build --check` on every example Dockerfile (syntax & Docker build-check lint).
   - [ ] Also run real `docker buildx build` smoke builds against minimal temp fixtures during implementation (cleaned up afterwards) to prove every example compiles and runs cleanly.

## My Review
I will generally go with your recommendations and see my x's
