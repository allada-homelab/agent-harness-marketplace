---
type: Best-Practice Rule
title: Enumerate workspace members with `uv workspace list` in monorepo CI
description: Enumerate workspace members with `uv workspace list` in monorepo CI.
tags: [workspaces, monorepo, ci]
x-bp-when: workspace
x-bp-requires: uv>=0.10.0
---

**What.** `uv workspace list` (stable since uv 0.10.0) prints every
member of a uv workspace, root included, one name per line (`--paths`
prints absolute paths instead; there is no `--output-format json` in uv
0.13.7). Use it to drive per-member CI matrices instead of hardcoding the
member list.

**Why.** A hardcoded member list in CI drifts the moment someone adds a
package to the workspace — the matrix silently skips the new member
(unbuilt, untested) until somebody notices. `uv workspace list` derives
the set from `[tool.uv.workspace]` globs, so it can't fall out of sync.

**How.**

```bash
for m in $(uv workspace list); do
  echo "::group::$m"; uv run --package "$m" pytest; echo "::endgroup::"
done
```

**When NOT to apply.** A workspace whose CI just syncs and tests the root
(`uv sync --locked --all-packages` covers all members in one job, UVP-077) doesn't need
enumeration — this is for *per-member* build/test/publish steps.
