---
type: Best-Practice Rule
title: Compose groups with `include-group`; never duplicate packages across groups
description: Compose groups with `include-group`; never duplicate packages across groups.
tags: [dependencies]
---

**What.** When two groups share dependencies, use PEP 735's
`include-group` directive rather than copy-pasting packages into both
group lists.

**Why.** Duplication is a maintenance trap. Bumping `pytest` from
`>=8` to `>=8.1` in `test` but forgetting to bump the copy in `ci`
creates a resolver that has to pick a version satisfying *both*
constraints — works until it doesn't, and the failure mode is a
cryptic resolution error five months later when an unrelated package
tightens its peer constraint.

`include-group` makes the relationship explicit: `ci` *includes*
`test`, which means dependencies and version constraints flow through
exactly once.

**How.**

```toml
[dependency-groups]
test = ["pytest>=8.1", "pytest-cov", "coverage"]
ci = [
  {include-group = "test"},        # pulls in test deps verbatim
  "tox",                            # CI-only addition
]
docs = ["mkdocs", "mkdocs-material"]
all = [
  {include-group = "test"},
  {include-group = "docs"},
]
```

PEP 735 prohibits cycles — `a` including `b` including `a` raises a
resolution error at install time. Linear or DAG-shaped inclusion is
fine and common.

**When NOT to apply.** Never. Composing a parent from groups that
share nothing is fine too: uv's own example builds `dev` from disjoint
`lint` and `test` groups
([uv docs — nesting groups](https://docs.astral.sh/uv/concepts/projects/dependencies/#nesting-groups)).
