---
type: Best-Practice Rule
title: Put uv settings at the workspace root, in one file
description: Put uv settings at the workspace root, in one file; member settings and a shadowed `[tool.uv]` are ignored.
tags: [workspaces, configuration]
x-bp-when: workspace
generated: {by: "process:rules-sweep", at: "2026-12-21T11:26:19.191906Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:26:19.191906Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
sources:
  - {id: "uv-indexes", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/indexes.md"}
  - {id: "uv-changelog-0-14", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md"}
---

**What.** In a workspace, keep `[tool.uv]` settings in the root
`pyproject.toml`. Members keep only per-project fields such as
`[tool.uv.sources]`, `[[tool.uv.index]]` (without per-index settings),
`package` and `cache-keys`. Don't put both a
`uv.toml` and a `[tool.uv]` table in the same directory.

**Why.** Settings in the wrong place silently do nothing:

- **Member settings are ignored.** uv begins its configuration search at the workspace root and ignores configuration in members ([uv docs — configuration files](https://docs.astral.sh/uv/concepts/configuration-files/)). On uv 0.13.7, a member's `required-version = "==0.1.0"` let `uv lock` exit 0, and a member's `constraint-dependencies` or `override-dependencies` pinning `iniconfig==1.1.1` still locked `iniconfig` 2.3.1. No warning in either case.
- **Some settings are read only from the root `pyproject.toml`.** `override-dependencies`, `build-constraint-dependencies` and `exclude-dependencies` are never read from `uv.toml` ([uv settings reference](https://docs.astral.sh/uv/reference/settings/#override-dependencies)). On uv 0.13.7, `override-dependencies` in a root `uv.toml` was ignored without a warning.
- **Per-index settings are read from the root.** A member may define a `[[tool.uv.index]]` that its own `[tool.uv.sources]` references, but `cache-control`, `ignore-error-codes` and `ignore-file-sizes` are read from the workspace configuration ([uv docs — indexes](https://docs.astral.sh/uv/concepts/indexes/)). Define any index that needs them in the root `pyproject.toml`, even if only one member uses it. Observed on uv 0.14.0 against a server that answered every request with HTTP 500: a member-defined index with `ignore-error-codes = [500]` still failed with the 500 (same as with no setting), and the same index defined at the root had the 500 ignored. Only `ignore-error-codes` was run; the other two rest on the docs (a 403 would not show the difference, since uv treats 403 as not-found by default).

  Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/indexes.md
  > However, per-index settings such as `cache-control`, `ignore-error-codes`, and
  > `ignore-file-sizes` are read from the workspace configuration. To apply these settings, define
  > the index at the workspace root, even if only one member uses it.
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
