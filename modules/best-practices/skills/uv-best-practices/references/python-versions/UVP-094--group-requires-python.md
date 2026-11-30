---
type: Best-Practice Rule
title: Give a dependency group its own `requires-python` instead of raising the project floor
description: Give a dependency group its own `requires-python` in `[tool.uv.dependency-groups]` instead of raising the project floor.
tags: [dependencies, compatibility]
---

**What.** When a dependency group (a dev tool, a docs builder) needs a
newer Python than the project supports, scope the constraint to that
group in `[tool.uv.dependency-groups]`. Don't raise
`[project] requires-python`.

**Why.** "By default, dependency groups must be compatible with your
project's `requires-python` range"
([docs](https://docs.astral.sh/uv/concepts/projects/dependencies/#group-requires-python)).
Add `numpy>=2.3` to `dev` in a project with `requires-python = ">=3.10"`
and `uv lock` (0.13.7) fails, and its hint points at the wrong fix:

```
hint: The `requires-python` value (>=3.10) includes Python versions that are not supported by your dependencies (e.g., all of:
    numpy>=2.3.0,<=2.4.0rc1
    numpy>=2.4.1,<=2.4.6
 only support >=3.11). Consider using a more restrictive `requires-python` value (like >=3.11).
```

Following that hint changes the published metadata, and every
consumer on 3.10 silently loses the package, all to satisfy a tool
they never install.

**How.**

```toml
[project]
name = "example"
version = "0.1.0"
requires-python = ">=3.10"

[dependency-groups]
dev = ["numpy>=2.3"]

[tool.uv.dependency-groups]
dev = {requires-python = ">=3.12"}
```

`uv lock` then succeeds, and the lockfile scopes the group's packages
with a marker:

```toml
[package.dev-dependencies]
dev = [
    { name = "numpy", marker = "python_full_version >= '3.12'" },
]
```

In review, a diff that raises `requires-python` in the same change
that adds a dev tool is the signal to check for this.

**When NOT to apply.** When the runtime code itself now needs the
newer Python (new syntax, a runtime dependency that dropped the old
minor). Then raising the project floor is the honest change.
