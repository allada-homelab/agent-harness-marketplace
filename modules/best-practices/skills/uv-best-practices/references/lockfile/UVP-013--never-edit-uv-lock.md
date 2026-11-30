---
type: Best-Practice Rule
title: Never manually edit `uv.lock` — it's fully generated
description: Never manually edit `uv.lock` (uv refuses to parse a tampered lock); pin transitives with `constraint-dependencies`, overrides only as a last resort.
tags: [lockfile]
---

**What.** Treat `uv.lock` as machine-generated. Don't open it in an
editor to "just tweak a version" or "remove a transitive you don't
want."

**Why.** The uv docs say `uv.lock` "is managed by uv and should not be
edited manually"
([project layout](https://docs.astral.sh/uv/concepts/projects/layout/#the-lockfile)).
Two failure modes:

1. **The lock stops parsing.** Each entry records the version together with its wheel and sdist file names and hashes. Changing a version string by hand leaves those out of step, and every command that reads the lock (`uv sync`, `uv lock --check`, `uv run`) fails with "Failed to parse `uv.lock`" until the edit is reverted or the lock is regenerated.
2. **Dependency-graph inconsistency.** The lockfile encodes the *resolved* dependency graph — which version of A satisfies B's constraint, which version of B was picked given C's. Editing one entry doesn't update the others; the graph becomes internally inconsistent.

If you need a specific transitive version pinned, do it in
`pyproject.toml` and re-lock.

**How.** Bound a direct dependency in `[project] dependencies`. Bound
or pin a transitive one with `constraint-dependencies`: a constraint
only narrows the versions uv may pick, and adds no dependency of its
own
([dependency constraints](https://docs.astral.sh/uv/concepts/resolution/#dependency-constraints)).

```toml
# pyproject.toml — pin via constraint, not via lockfile edit
[project]
dependencies = [
  "fastapi",
  "pydantic>=2.5,<2.6",      # bound a direct dependency
]

[tool.uv]
constraint-dependencies = [
  "starlette<0.37",           # bound a transitive dependency
]
```

Then `uv lock` to regenerate. The lockfile is always derived; the
project file is always the source of truth.

Use `override-dependencies` only as a last resort, when you *know* a
dependency's metadata is wrong (for example, an upper bound that is too
strict). An override replaces every declared requirement on that
package, including your own direct one, so it can widen bounds and
hide a real incompatibility
([dependency overrides](https://docs.astral.sh/uv/concepts/resolution/#dependency-overrides)).
With `override-dependencies = ["anyio==3.0.0"]`, uv 0.13.7 locks anyio
3.0.0 even when `[project] dependencies` asks for `anyio>=4`.

**When NOT to apply.** Never. There's no legitimate reason to hand-edit
`uv.lock`. If you think there is, the right answer is in
`pyproject.toml` or `[tool.uv]` constraints.
