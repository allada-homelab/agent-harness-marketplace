---
type: Best-Practice Rule
title: Workspace inter-member deps need both `[project.dependencies]` and `[tool.uv.sources]` with `workspace = true`
description: Workspace inter-member deps need both `[project.dependencies]` and `[tool.uv.sources]` with `workspace = true`.
tags: [workspaces, dependencies]
x-bp-when: workspace
---

**What.** When workspace member `app` depends on workspace member
`lib`, you need *two* entries in `app`'s pyproject.toml:

```toml
# packages/app/pyproject.toml
[project]
dependencies = ["lib"]              # the regular PEP 508 dep

[tool.uv.sources]
lib = { workspace = true }          # tells uv "resolve this from the workspace, not PyPI"
```

**Why.** Without the `[tool.uv.sources]` entry, uv tries to resolve
`lib` from PyPI. If `lib` doesn't exist on PyPI (almost always the
case for internal workspace packages), the resolver fails with a
"could not find a version that satisfies the requirement" error —
not "did you mean the workspace member?" The error points at PyPI;
the fix is in your local config. This is the most common workspace
setup footgun (per
[dev.to/aws "3 things I wish I knew"](https://dev.to/aws/3-things-i-wish-i-knew-before-setting-up-a-uv-workspace-30j6)).

**How.** Every inter-member dep needs both entries. There's no shorthand.

```toml
# packages/api/pyproject.toml
[project]
name = "api"
dependencies = [
  "fastapi",
  "models",                          # workspace member
  "shared-types",                    # workspace member
]

[tool.uv.sources]
models = { workspace = true }
shared-types = { workspace = true }
```

Optionally, you can mark a workspace member as not packaged
(`package = false` in its own pyproject) if it's purely an internal
library that should never be built into a wheel.

**When NOT to apply.** If you're not using workspaces (UVP-006), this
rule is moot. Within a workspace, *always* both entries.
