---
type: Best-Practice Rule
title: Set `[tool.uv] add-bounds` to control how `uv add` writes constraints
description: Set `[tool.uv] add-bounds` to control how `uv add` writes constraints.
tags: [dependencies, versioning]
x-bp-when: uv-settings
x-bp-requires: uv>=0.10.0
---

**What.** The `add-bounds` setting (stable since uv 0.10.0) controls the
default version constraint `uv add <pkg>` writes: `"lower"` (default —
`>=1.2.3`), `"major"` (`>=1.2.3,<2`), `"minor"` (`>=1.2.3,<1.3`), or
`"exact"` (`==1.2.3`). Override per-invocation with `uv add --bounds <value>`.

**Why.** The default `"lower"` keeps future patch/major upgrades open,
which is correct for most application deps and avoids the upper-bound
trap (UVP-003). A team that wants tighter SemVer gating can set this once
in `[tool.uv]` instead of hand-editing the constraint after every
`uv add`, so the policy is declared rather than remembered.

**How.**

```toml
[tool.uv]
add-bounds = "lower"   # default — writes >=X.Y.Z
# add-bounds = "exact" # writes ==X.Y.Z, for pinned infra only
```

**When NOT to apply.** `"exact"` defeats the point of `uv.lock` for
ordinary projects (every `uv add` adds a pin you must bump by hand) —
reserve it for tooling/infra. Never set `"minor"`/`"major"` on a
*published library*: tight upper bounds on your deps propagate pain to
your consumers (UVP-003 applies to your own deps too).
