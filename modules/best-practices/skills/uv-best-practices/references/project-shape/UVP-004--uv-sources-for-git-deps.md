---
type: Best-Practice Rule
title: Git and path deps go in `[tool.uv.sources]`, not raw URLs in `[project.dependencies]`
description: Git and path deps go in `[tool.uv.sources]`, not raw URLs in `[project.dependencies]` (a raw URL ships in wheel metadata and uv refuses URL deps from registry packages).
tags: [dependencies, configuration]
---

**What.** When a dependency comes from a git repo or a local path,
declare a normal PEP 508 spec in `[project.dependencies]` and the
source override in `[tool.uv.sources]`. Don't put `git+https://...`
or `file://...` URLs directly in `[project.dependencies]`.

**Why.** A raw URL in `[project.dependencies]` goes into the built
wheel's metadata as a URL dependency, and uv refuses URL dependencies
that come from registry packages
([uv resolver internals](https://docs.astral.sh/uv/reference/internals/resolver/#url-dependencies)),
so a consumer cannot install the published package with uv. Everyone
else who installs it inherits a hard dependency on git and network
access to that URL. `[tool.uv.sources]` is read only by uv
([uv docs — dependency sources](https://docs.astral.sh/uv/concepts/projects/dependencies/#dependency-sources))
and is not written into the built metadata: a wheel built from a
project with `helper = { path = "../helper" }` carries only
`Requires-Dist: helper`. Check that the package also resolves without
the sources with `uv build --no-sources` (UVP-026).

**How.**

```toml
[project]
name = "myapp"
dependencies = [
  "httpx",                    # normal PyPI dep
  "internal-lib",             # name only — source is below
]

[tool.uv.sources]
# git dep — pinned to a tag for reproducibility
internal-lib = { git = "ssh://git@github.com/myorg/internal-lib", tag = "v1.2.3" }

# alternative: pin to a rev (commit SHA) for tighter reproducibility
# internal-lib = { git = "...", rev = "abc123..." }

# local path dep, editable for dev workflow
local-helper = { path = "../local-helper", editable = true }
```

For workspace members, the source is `{ workspace = true }`:

```toml
[tool.uv.sources]
sibling-pkg = { workspace = true }
```

**When NOT to apply.** Throwaway prototypes that won't be published
— a raw `git+https://...` is shorter. Don't do this in anything that
ships. If contributors also develop with another tool, that tool
ignores `[tool.uv.sources]`, so the source must be re-declared in its
own format.
