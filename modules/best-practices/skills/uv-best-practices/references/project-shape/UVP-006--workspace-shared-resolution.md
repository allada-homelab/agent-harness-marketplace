---
type: Best-Practice Rule
title: Use a workspace only when members share lockfile resolution
description: Use a workspace only when members share lockfile resolution; test each member after `uv sync --package <member>` to catch undeclared imports.
tags: [workspaces, monorepo]
x-bp-when: workspace
---

**What.** [uv workspaces](https://docs.astral.sh/uv/concepts/projects/workspaces/)
let multiple packages in one repo share a single `uv.lock`. Members
list under `[tool.uv.workspace]` in the root pyproject.toml. This is
the right shape **only when** the members' dependency requirements
genuinely resolve to a single coherent set.

**Why.** Workspaces force a single shared resolution. If member A
needs `pydantic==1.x` and member B needs `pydantic==2.x`, uv
*cannot* satisfy both — workspaces don't support per-member virtual
environments. The resolution error is loud but the fix is
"un-workspace your repo," which is a major refactor.

Three other ways workspaces silently hurt:

1. **`requires-python` becomes the intersection.** uv resolves the whole workspace against the *strictest* member's floor. Adding a new member with `requires-python = ">=3.13"` silently raises the floor on every existing member that was happy with 3.10 — including their tests and CI.
2. **`default-groups` is workspace-wide.** Each member can't have its own. If one member has heavy dev deps and another is lean, both pay the cost.
3. **Undeclared imports pass.** uv can't stop one member from importing a package that only another member declares ([uv workspaces docs](https://docs.astral.sh/uv/concepts/projects/workspaces/#when-not-to-use-workspaces)). The member's tests pass in the shared venv, then it breaks when installed alone or published. Catch it by running each member's tests after `uv sync --package <member>`, which installs only that member and its own dependencies: an import of a sibling's dependency then fails with `ModuleNotFoundError`.

**How.** When a workspace is right:

```toml
# root pyproject.toml — at the repo root
[project]
name = "monorepo-root"
version = "0"
requires-python = ">=3.12"

[tool.uv.workspace]
members = ["packages/*"]
exclude = ["packages/seeds"]
```

Each member is a normal package with its own `pyproject.toml`.

The historical "leading `./` in member paths breaks discovery"
footgun ([uv#16285](https://github.com/astral-sh/uv/issues/16285))
was fixed in a late-2025 uv release. Projects on older uv versions
should still write `"packages/*"`, not `"./packages/*"`; on 0.9.3+
either form works, but the bare-glob form remains the convention.

**When NOT to apply.**

- **Conflicting deps.** Two services that need different major versions of the same library — separate them into independent projects with independent lockfiles.
- **Different Python floors.** A legacy service on 3.10 and a new service on 3.13 — keep separate.
- **You just want code colocation, not shared resolution.** A repo with multiple unrelated projects works fine with separate pyproject.toml files and no workspace; the developer experience is barely worse and resolution stays decoupled.

Workspaces are the right tool for **one logical product spread across
linked packages**, not for **a monorepo with N services**.
