---
type: Best-Practice Rule
title: Declare mutually-exclusive extras/groups with `[tool.uv] conflicts`
description: "Declare mutually-exclusive extras/groups with `[tool.uv] conflicts` (bare `{ package = … }` form is preview: package-conflicts)."
tags: [dependencies, configuration]
x-bp-when: uv-settings
---

**What.** When two extras (or two dependency groups) install
incompatible packages — the canonical case is CPU vs GPU builds of
PyTorch — declare them as conflicting so uv resolves each branch
separately instead of attempting a single universal resolution:

```toml
[project.optional-dependencies]
cpu = ["torch>=2.4 ; platform_machine != 'aarch64'"]
gpu = ["torch>=2.4"]

[tool.uv]
conflicts = [
  [
    { extra = "cpu" },
    { extra = "gpu" },
  ],
]
```

The field was added in uv 0.5.3 and is documented under
[uv resolution concepts](https://docs.astral.sh/uv/concepts/resolution/#conflicting-dependencies).

**Why.** Without `conflicts`, uv tries to lock a single environment
that satisfies *both* extras simultaneously. For mutually-incompatible
extras this fails in one of two ugly ways:

1. **Resolution error.** uv reports "no version of `torch` satisfies both `+cpu` and `+cu121` index requirements" — the error mentions the package but not that the *config* is asking for an impossible thing. Users add `--resolution=lowest` or pin versions, neither of which helps.
2. **Wrong wheel installed.** If both extras happen to share a version that "satisfies" both constraints on paper (e.g. the CPU wheel matches the GPU version string), uv picks one and the lockfile pins it. Then `uv sync --extra gpu` silently installs the CPU wheel because that's what was locked. The runtime error ("no CUDA device available") shows up at first GPU op.

Declaring the conflict tells uv "fork the resolution: lock one branch
per extra, never mix them." The lockfile encodes both forks and
`--extra cpu` / `--extra gpu` each get the right wheel.

**How.**

```toml
# PyTorch CPU / CUDA / ROCm — three-way conflict
[project.optional-dependencies]
cpu  = ["torch>=2.4"]
cu121 = ["torch>=2.4"]
rocm = ["torch>=2.4"]

[tool.uv]
conflicts = [
  [
    { extra = "cpu" },
    { extra = "cu121" },
    { extra = "rocm" },
  ],
]

[[tool.uv.index]]
name = "pytorch-cpu"
url = "https://download.pytorch.org/whl/cpu"
explicit = true

[[tool.uv.index]]
name = "pytorch-cu121"
url = "https://download.pytorch.org/whl/cu121"
explicit = true

[tool.uv.sources]
torch = [
  { index = "pytorch-cpu",  extra = "cpu" },
  { index = "pytorch-cu121", extra = "cu121" },
]
```

`conflicts` also works for dependency groups (PEP 735), using the
`group` key instead of `extra`:

```toml
[dependency-groups]
backend-redis = ["redis>=5"]
backend-memcached = ["pymemcache>=4"]

[tool.uv]
conflicts = [
  [
    { group = "backend-redis" },
    { group = "backend-memcached" },
  ],
]
```

Each entry in `conflicts` is an array of 2+ extras/groups; the outer
array can hold multiple independent conflict sets.

In a workspace, all members share one lockfile, so extras in *different*
members can conflict too. Declare those in the root `pyproject.toml` with
the `package` key. The `{ package, extra }` and `{ package, group }`
forms are stable; uv 0.13.7 locks them with no preview warning:

```toml
[tool.uv]
conflicts = [
  [
    { package = "member1", extra = "cpu" },
    { package = "member2", extra = "gpu" },
  ],
]
```

`{ package = "member1" }` with no `extra` or `group` names that
member's own `[project.dependencies]`. That bare form is still a preview
feature (`package-conflicts`): `uv lock` warns
"Declaring conflicts for packages (`package = ...`) is experimental
and may change without warning" until you pass
`--preview-features package-conflicts` or set
`preview-features = ["package-conflicts"]`, and its behavior may
change in any release.

**When NOT to apply.** Extras / groups that *can* coexist — the
common case. Adding entries to `conflicts` for compatible extras
makes uv fork resolution unnecessarily, bloating the lockfile and
slowing every `uv sync`. Only declare a conflict when the packages
involved are genuinely mutually exclusive.
