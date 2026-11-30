# Docker Best Practices & Examples — Scoping Plan

Scoping documents for expanding `modules/best-practices/skills/containers-best-practices/` with complete, rule-annotated Dockerfile examples, new language/ecosystem rule families, and general optimization rules.

## Agreed Baseline

1. **Deliverables (Option A):**
   - Complete, rule-annotated standalone example Dockerfiles (one focused example per stack/archetype, not one kitchen-sink mega-Dockerfile).
   - New language-specific rule families under `references/` wired into `SKILL.md`, `## Applicability`, `INDEX.md`, and `containers-audit`.
   - Gap-fill new general `DOCKER-*` / `SEC-*` rules uncovered during research.
2. **Format (Both):**
   - Standalone lintable `.Dockerfile` files (and baseline `.dockerignore`) under `skills/containers-best-practices/examples/`.
   - Companion markdown guides (`examples/README.md` + per-language `references/*.md`) explaining trade-offs and linking every line back to stable rule IDs.
3. **Verification:**
   - Research and verify every flag, cache path, base tag, and version floor against upstream docs before writing rules.
   - Validate every standalone example with `docker buildx build --check` (and smoke-build checks where feasible).
   - Run `modules/best-practices/tools/render-index.sh`, `modules/best-practices/tools/lint.sh`, manifest regeneration, and `bin/check.sh`.

## Existing Coverage in `containers-best-practices`

Before adding new rules, note what is already covered in `modules/best-practices/skills/containers-best-practices/`:

- `references/dockerfile.md` (`DOCKER-001`–`DOCKER-039`): multi-stage builds, named stages, digest pins, layer ordering, minimal `COPY`, non-root `USER <uid>:<gid>`, no `sudo`, `tini`/PID 1, `HEALTHCHECK`, BuildKit cache & secret mounts, `${TARGETARCH}` cache scoping, `apt` `docker-clean` removal + paired `update`/`install` + `--no-install-recommends`, `pip --no-cache-dir`, HereDoc + `pipefail`, `COPY --link`/`--exclude`/`--parents`, bind-mounting build inputs, `# syntax=docker/dockerfile:1`, `docker build --check`, reproducible timestamps.
- `references/security-build.md` (`SEC-001`–`SEC-031`): `.dockerignore` coverage, BuildKit, secret & SSH mounts, literal version+digest pairs, `.env`/`.git` bans, hardened bases, Trivy CI scanning, read-only rootfs (`SEC-031`).
- `references/uv-python.md` (`UV-001`–`UV-012`): distroless `COPY --from=ghcr.io/astral-sh/uv`, two-pass bind-mount sync, `UV_LINK_MODE=copy`, `UV_COMPILE_BYTECODE=1`, `--locked` vs `--frozen`, `--no-editable` multi-stage copy, `UV_PYTHON_DOWNLOADS=0`, workspaces, `UV_TOOL_BIN_DIR`, `UV_NO_DEV`, Trixie migration, `.venv` anonymous volume.
- `references/buildx.md`, `references/compose.md`, `references/devcontainer.md`: buildx, Compose, and dev container rule sets.

**Main gaps:** no complete end-to-end reference Dockerfiles; no language rule families beyond Python + `uv`; several high-impact general Dockerfile optimizations not yet codified as rules (`COPY --chown`, ephemeral `--mount=from=`, Alpine `apk` hygiene, parallel BuildKit stage DAGs, `STOPSIGNAL`, builder `-dev` vs runtime `.so` split, read-only rootfs Dockerfile prep).

## Review Documents

Review each part below and mark what you want to **Keep**, **Promote**, or **Drop**:

| Doc | Scope |
|---|---|
| [`01-languages-and-runtimes.md`](./01-languages-and-runtimes.md) | Exhaustive tiers for languages & runtimes (Python, Go, Node/TS, Rust, Bun, React/SPA, Polyglot, JVM, .NET, C/C++, PHP, Ruby, Elixir, GPU/ML) |
| [`02-tools-and-package-managers.md`](./02-tools-and-package-managers.md) | Exhaustive tiers for package managers, build tools, mounts, CLI tooling, native addons, codegen, and private auth |
| [`03-base-images-and-runtimes.md`](./03-base-images-and-runtimes.md) | Exhaustive tiers for base images (`*-slim`, Distroless, `scratch`, unprivileged static servers, Alpine, DHI, Chainguard, Chiseled) |
| [`04-general-optimizations-and-hardening.md`](./04-general-optimizations-and-hardening.md) | Exhaustive tiers for general Dockerfile optimizations, security hardening, and anti-patterns (tagging existing rules vs new gaps) |
| [`05-application-archetypes-and-examples.md`](./05-application-archetypes-and-examples.md) | Exhaustive tiers for app shapes, proposed standalone `examples/` roster, rule-to-example matrix, and open decisions |

## Proposed Target Layout

```text
modules/best-practices/skills/containers-best-practices/
├── SKILL.md                             # updated index + new ## Applicability tags + examples table
├── references/
│   ├── dockerfile.md                    # + new general DOCKER-* rules
│   ├── security-build.md                # + optional hardening / private-auth notes
│   ├── uv-python.md                     # verified UV-* rules + minor gaps
│   ├── go.md                            # NEW: GO-* rules
│   ├── node-js.md                       # NEW: NODE-* rules (Node, TS, npm, pnpm, bun, React/Next.js)
│   └── rust.md                          # NEW: RUST-* rules
└── examples/
    ├── README.md                        # index, selection guide, allowlist .dockerignore, trade-offs
    ├── .dockerignore                    # annotated gold-standard denylist baseline
    ├── python-uv.Dockerfile
    ├── python-uv-native.Dockerfile
    ├── go.Dockerfile
    ├── node-ts-npm.Dockerfile
    ├── bun-ts.Dockerfile
    ├── react-spa-nginx.Dockerfile
    ├── rust.Dockerfile
    ├── polyglot.Dockerfile
    └── cli-tools.Dockerfile
```

*(Exact example list and optional additions like `python-pip.Dockerfile`, `node-ts-pnpm.Dockerfile`, and `nextjs-standalone.Dockerfile` are tracked in [`05-application-archetypes-and-examples.md`](./05-application-archetypes-and-examples.md).)*

## Open Decisions to Confirm

1. **Final language & tool roster:** Which Tier 1/2/3 items across Parts 1–5 to keep, promote, or drop?
2. **Polyglot pairing:** Should `polyglot.Dockerfile` pair **React/Vite + Python/uv**, **React/Vite + Go**, or both?
3. **Digest pins in examples:** Use **real live-resolved multi-arch digests** (runnable & checkable immediately, kept fresh by Renovate/sweeps) or **placeholder digests** (`@sha256:<digest>`)?
4. **Live test scope:** Run `docker buildx build --check` on every example only, or also smoke-build each example against minimal temporary fixtures during implementation?
