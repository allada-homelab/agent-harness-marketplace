---
type: Best-Practice Rule
title: Enable ruff's `PT` family to enforce pytest style mechanically
description: Enable ruff's `PT` family to mechanically enforce pytest style (`pytest.raises` on a broad exception without `match=`, wrong `parametrize` shapes, unittest-style asserts); don't list the removed PT004/PT005 in `ignore`.
tags: [testing, linting]
x-bp-when: pytest
---

**What.** Ruff's `PT` rules (from flake8-pytest-style) catch common
pytest antipatterns: `unittest`-style assertions instead of plain
`assert`, `pytest.raises` on a broad exception such as `ValueError`
with no `match=` (PT011 fires only for broad types), wrong
`@pytest.mark.parametrize` argument shapes, and similar. Add `"PT"` to
your ruff `select`.

**Why.** PY-030–PY-035 describe pytest *structure*; `PT` enforces it
automatically so reviewers don't have to. It's the mechanical complement
to the judgment rules — cheap, consistent, and catches drift as the suite
grows.

**How.**

```toml
[tool.ruff.lint]
extend-select = ["PT"]
ignore = ["PT003", "PT013"]   # widely considered over-opinionated
```

Do not list PT004 or PT005: ruff removed them in 0.8.0, and ruff 0.17.3
warns `The following rules have been removed and ignoring them has no
effect: PT004`.

**When NOT to apply.** Non-pytest test suites (`unittest`, `nose`) — the
rules assume pytest idioms. A few `PT` rules are contentious; ignore the
specific ones your team disagrees with rather than dropping the family.
