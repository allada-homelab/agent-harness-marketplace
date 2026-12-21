---
type: Best-Practice Rule
title: "`--locked` validates lock vs `pyproject.toml`; `--frozen` skips validation — they're not interchangeable"
description: "`--locked` validates lock vs `pyproject.toml`; `--frozen` skips validation (both still install the project — use `--no-install-project` to skip it) — they're not interchangeable."
tags: [lockfile, ci]
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:08.928618Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:08.928618Z", x-bp-against: "uv 0.14.0 sync docs; uv#9379"}
sources:
  - {id: "uv-sync-docs", resource: "https://github.com/astral-sh/uv/blob/0.14.0/docs/concepts/projects/sync.md"}
  - {id: "uv-9379", resource: "https://github.com/astral-sh/uv/issues/9379"}
---

**What.** Two superficially-similar flags with importantly different
semantics:

- **`uv sync --locked`** — Reads `uv.lock`. *Validates* that the lockfile is up-to-date with `pyproject.toml`. **Errors if not.** Builds and installs the project package along with deps.
- **`uv sync --frozen`** — Reads `uv.lock` as-is. *Skips* the lock-vs-pyproject check. Still installs the project package; skipping it is a separate flag, `--no-install-project`.

They aren't interchangeable. Pick by intent.

**Why.** Three real-world failure modes from confusing them:

1. **Using `--frozen` in CI hides stale lockfiles.** A PR that modifies `pyproject.toml` (adds a dep, tightens a constraint) but forgets to run `uv lock` produces an out-of-date `uv.lock`. With `--frozen`, CI happily proceeds with the *old* lockfile — tests pass, the PR merges, and production silently installs different versions than what was reviewed.
2. **Switching from `--frozen` to `--locked` in Docker can trigger a project build.** A deps-only layer (`--no-install-project`, source copied later) that switches to `--locked` must now read the project's metadata to validate the lock. With dynamic metadata (`dynamic = ["version"]`) that means building the project, even with `--no-install-project`. If the build is non-trivial (maturin, hatch-fancy-pypi-readme, etc.), it can fail or pull in toolchain you didn't include in that layer ([uv#9379](https://github.com/astral-sh/uv/issues/9379)).
3. **`--frozen --group <name>` used to swallow typos silently.** Before uv 0.6.0, `uv sync --frozen --group does-not-exist` succeeded with no warning — the group name was silently ignored against the frozen lockfile. uv 0.6.0 changed this so that `--frozen` still validates that requested groups exist in the lockfile, surfacing the typo. If you're on a pre-0.6.0 uv, a misspelled group is invisible; pin a newer uv via `[tool.uv] required-version` (UVP-008) to get the loud failure.

Both install the same set: deps plus the project, unless
`--no-install-project` is passed. The difference is the check, and that
the check needs project metadata. A deps-only layer wants
`--no-install-project` explicitly with either flag.

**How.**

```bash
# CI and deploys — enforce lockfile is current, install everything
uv sync --locked

# The three --frozen exceptions below: validated by a prior `uv lock --check`
# gate, a dynamic-metadata deps-only stage, or a workspace pass-1 stage
uv sync --frozen --no-dev --no-install-project

# Local dev — usually no flag (auto-locks); --locked if you want loud failure
uv sync
```

`--frozen` is the exception, and only in these three cases (the same list
as UV-005):

1. **A separate `uv lock --check` gate already ran** in the same pipeline,
   so the validation `--frozen` skips has been done.
2. **A deps-only layer with dynamic metadata** (`dynamic = ["version"]`)
   where the project can't be built yet: `--locked` needs the project's
   metadata and would build it ([uv#9379](https://github.com/astral-sh/uv/issues/9379)).
3. **A workspace pass-1 stage** where the member `pyproject.toml` files
   aren't copied yet, so validation can't run (the final sync uses
   `--locked`).

Anywhere else, use `--locked`.

For Dockerfile two-pass syncs and when `--locked` vs `--frozen` applies
inside container builds, see
[UV-002](../../../containers-best-practices/references/uv-python/UV-002--uv-two-pass-sync.md)
and [UV-005](../../../containers-best-practices/references/uv-python/UV-005--locked-vs-frozen.md)
in `containers-best-practices`.

**When NOT to apply.** Local interactive development is one place
bare `uv sync` (no flag) is acceptable — it auto-syncs the lockfile
when `pyproject.toml` changes, which is what you want when iterating.
CI and deploys should always pick `--locked` by default (or `--frozen`
only when a separate `uv lock --check` gate already ran).
