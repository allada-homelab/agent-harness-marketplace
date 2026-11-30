---
type: Best-Practice Rule
title: Put uv settings at the workspace root, in one file
description: Put uv settings at the workspace root, in one file; member settings and a shadowed `[tool.uv]` are ignored.
tags: [workspaces, configuration]
x-bp-when: workspace
---

**What.** In a workspace, keep `[tool.uv]` settings in the root
`pyproject.toml`. Members keep only per-project fields such as
`[tool.uv.sources]`, `package` and `cache-keys`. Don't put both a
`uv.toml` and a `[tool.uv]` table in the same directory.

**Why.** Settings in the wrong place silently do nothing:

- **Member settings are ignored.** uv begins its configuration search at the workspace root and ignores configuration in members ([uv docs — configuration files](https://docs.astral.sh/uv/concepts/configuration-files/)). On uv 0.13.7, a member's `required-version = "==0.1.0"` let `uv lock` exit 0, and a member's `constraint-dependencies` or `override-dependencies` pinning `iniconfig==1.1.1` still locked `iniconfig` 2.3.1. No warning in either case.
- **Some settings are read only from the root `pyproject.toml`.** `override-dependencies`, `build-constraint-dependencies` and `exclude-dependencies` are never read from `uv.toml` ([uv settings reference](https://docs.astral.sh/uv/reference/settings/#override-dependencies)). On uv 0.13.7, `override-dependencies` in a root `uv.toml` was ignored without a warning.
- **`uv.toml` shadows `[tool.uv]`.** When both are present in one directory, uv reads `uv.toml` and ignores the adjacent `[tool.uv]` table. uv 0.13.7 does warn here (``Found both a `uv.toml` file and a `[tool.uv]` section in an adjacent `pyproject.toml` ``) and lists the ignored fields.

**How.**

```toml
# pyproject.toml at the workspace root
[tool.uv.workspace]
members = ["packages/*"]

[tool.uv]
required-version = ">=0.13"
constraint-dependencies = ["urllib3>=2"]
```

```toml
# packages/api/pyproject.toml: per-project fields only
[tool.uv.sources]
models = { workspace = true }
```

**When NOT to apply.** A project that is not a workspace has one
`pyproject.toml`, so its settings are already at the root. The
`uv.toml` precedence rule still applies to it.
