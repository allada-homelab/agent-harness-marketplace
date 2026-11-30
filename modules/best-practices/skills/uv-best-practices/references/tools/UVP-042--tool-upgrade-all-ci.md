---
type: Best-Practice Rule
title: "`uv tool upgrade --all` is unsafe in CI; pin or declare tools instead"
description: "`uv tool upgrade --all` is unsafe in CI; pin or declare tools instead."
tags: [ci, reproducibility, pinning]
x-bp-when: ci
---

**What.** `uv tool upgrade --all` is a *human convenience* command —
fine to type at a shell, dangerous to put in a CI step. CI's job is
reproducibility; "upgrade everything to whatever's latest on PyPI"
is the opposite of that. Use one of two reproducible alternatives
instead:

1. **Project tools in `[dependency-groups]`** (UVP-040). Locked, versioned, the same on every run.
2. **Standalone CLIs invoked via `uvx <tool>@<exact-version>`** (UVP-041). No persistent install state; the version pin is in CI config, not in a tool dir.

Use `uv tool list --show-with` (added in uv 0.7.3) to audit existing
tool environments before deciding what to migrate.

**Why.** `uv tool upgrade --all` in CI produces silent version drift
across runs that's invisible until something breaks:

1. **Same workflow file, different tool versions.** Two CI runs of the same workflow, an hour apart, can install different versions of `pre-commit`, `cookiecutter`, or anything else under `uv tool`. When run #2 fails and run #1 passed, "what changed?" is unanswerable from the git diff alone — the diff is empty.
2. **Persistent state across runs.** `uv tool install` writes to `~/.local/share/uv/tools/`. On a self-hosted runner that doesn't wipe between jobs, `uv tool upgrade --all` mutates global state visible to *every* subsequent job. Cross-pipeline pollution.
3. **Bypasses the lockfile.** Tools installed via `uv tool` don't appear in `uv.lock`. So the project's "what versions of what" record explicitly excludes them. Anything you want reproducible needs to be either in the lockfile (groups) or pinned at the call site (uvx with `@version`).

**How.**

```bash
# audit what's installed (uv 0.7.3+; --show-with reveals constraint-deps)
uv tool list --show-with

# pattern 1: migrate project tools to a group
uv add --group dev pytest ruff mypy
# remove the global installs
uv tool uninstall pytest ruff mypy

# pattern 2: pin standalone CLIs at the call site
# (in your CI yml, replace `uv tool upgrade --all && pre-commit run ...`)
uvx 'pre-commit@4.0.0' run --all-files
uvx 'cookiecutter@2.6.0' gh:cookiecutter/cookiecutter-pypackage
```

Local-only upgrade pattern (for the human who wants `pre-commit`
fresh on their laptop):

```bash
# perfectly fine locally — just not in CI
uv tool upgrade --all
```

If you genuinely need a refresh step in CI (e.g. a scheduled job
that opens a PR with new tool versions), do it explicitly as part of
the PR's own pinning workflow:

```yaml
# weekly tool-refresh job — opens PR with new pinned versions
- name: Refresh tool pins
  run: |
    # @latest: an unpinned uvx would reuse a cached or installed version (UVP-041)
    new_version="$(uvx pre-commit@latest --version | awk '{print $2}')"
    sed -i "s|pre-commit@[^']*|pre-commit@${new_version}|g" .github/workflows/*.yml
    # then commit + open PR
```

**When NOT to apply.** Throwaway personal CI for a hobby repo where
reproducibility doesn't matter. Even then, the cost of pinning is
one line per tool; the benefit is non-zero.
