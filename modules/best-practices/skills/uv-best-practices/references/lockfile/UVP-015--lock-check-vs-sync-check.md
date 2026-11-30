---
type: Best-Practice Rule
title: "`uv lock --check` and `uv sync --check` validate different things; compose, don't substitute"
description: "`uv lock --check` (lockfile vs `pyproject.toml`) and `uv sync --check` (env vs lockfile) are composable, not interchangeable — use both at the right gates."
tags: [lockfile, ci]
---

**What.** Two superficially-similar `--check` flags with **different
scopes**:

- **`uv lock --check`** — validates that `uv.lock` is up-to-date with respect to `pyproject.toml`. Does not touch the environment. Exits non-zero if the lockfile is stale. (Equivalent to the older `--locked` form of `uv lock`.)
- **`uv sync --check`** — added in uv 0.6.10. Validates that the **installed environment** matches `uv.lock`. Does not modify the environment. Exits non-zero if a package in the venv differs from the lockfile.

They're composable, not interchangeable: `lock --check` covers
"pyproject ↔ lockfile" drift, `sync --check` covers "lockfile ↔ venv"
drift. Use both at the gates that matter.

**Exit code (changed in 0.8.0):** a failed `--check` now exits with code
**1** — it was **2** in earlier uv. Any CI gate or script that branches
on `[ $? -eq 2 ]` to detect drift will silently treat a real failure as
success after the upgrade. Test for non-zero, not for `2`.

**Why.** Confusing the two leads to false-confidence CI:

1. **`sync --check` alone misses missing `uv lock` runs.** A PR adds a dep to `pyproject.toml` and forgets `uv lock`. The committed `uv.lock` is stale; the venv built from it doesn't match `pyproject.toml`'s intent. `uv sync --check` happily says "venv matches lockfile" — it does — and the stale lockfile sails through.
2. **`lock --check` alone misses environment drift.** A CI cache restores a stale `.venv` (against UVP-031's advice but it happens). The lockfile is current; the venv is not. `uv lock --check` passes; tests run against the wrong versions.

The CI shape that catches both is `uv lock --check` as a **pre-gate**
before any install work, then `uv sync --locked` to install. The
`--locked` flag on `sync` is the "do it" form; `--check` is the
"verify, don't do it" form. Both exist for a reason.

**How.**

```yaml
# .github/workflows/test.yml
jobs:
  validate:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@<40-char-commit-sha> # v5.0.0
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
          enable-cache: true

      # Pre-gate: lockfile is current w.r.t. pyproject.toml
      - name: Verify lockfile
        run: uv lock --check

      # Install from the lockfile, refuse if it's stale
      - run: uv sync --locked --dev

      # Optional: verify the installed env actually matches the lock
      # (mostly useful when caching .venv against UVP-031)
      - name: Verify environment matches lockfile
        run: uv sync --check
```

Common mistake: treating `uv sync --locked` and `uv sync --check` as
the same check. `--locked` *installs* (refusing on stale lockfile);
`--check` *only verifies* (refusing on env drift). One is the gate,
the other is the diagnostic.

**When NOT to apply.** Local dev shells where `uv sync` auto-relocks
on pyproject changes — neither `--check` flag is what you want there
(you want the auto-relock). The rule is for CI and other strict
gates.
