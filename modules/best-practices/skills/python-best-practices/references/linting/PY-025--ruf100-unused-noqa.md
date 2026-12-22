---
type: Best-Practice Rule
title: Enable `RUF100` (`unused-suppression-comment`) to flag unused suppression comments
description: "Enable `RUF100` (`unused-suppression-comment`) to flag unused `noqa`, `ruff: ignore` and range suppression comments so they don't accumulate as dead weight."
tags: [linting]
x-bp-when: ruff
generated: {by: "process:rules-sweep", at: "2026-12-21T11:31:40.909732Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:31:40.909732Z", x-bp-against: "ruff 0.17.8 (9c57bfb5156c)"}
---

**What.** `RUF100` (`unused-suppression-comment`) errors on
suppression comments whose referenced rule no longer fires: `# noqa:
CODE`, `# ruff: ignore[CODE]` and `# ruff: disable[CODE]` ranges (PY-088).
Observed on ruff 0.17.8: one file reported `Unused `noqa` directive` for
the first and `Unused suppression` for the other two. Add it to your rule
selection:

```toml
[tool.ruff.lint]
select = [..., "RUF100"]
```

(It's included in the broader `RUF` family from PY-021's
recommended config, so if you selected `"RUF"`, you already have it.)

Source: https://github.com/astral-sh/ruff/blob/9c57bfb5156c57d704518ceee4fbbc39545a5ace/docs/linter.md
> Ruff implements a special rule, [`unused-suppression-comment`](https://docs.astral.sh/ruff/rules/unused-suppression-comment/),
> under the `RUF100` code, to enforce that your suppressions are "valid"

**Why.** Suppression comments are deadweight if not pruned:

1. **They mask future issues.** A bare `# noqa: F841` (unused variable) on a line that was refactored — and the variable now *is* used — still tells future readers "the linter complained here." When a real F841 appears later, reviewers ignore it because "we always have noqa around here."
2. **They obscure intent.** `# noqa: E501` on a line that fits within 88 chars now reads like "this rule used to fire but doesn't anymore" — and either the comment is wrong, or the linter config changed and nobody updated the comments. RUF100 forces you to either fix the comment or recognize it's dead.
3. **They accumulate.** Over a year, a codebase accumulates dozens of `# noqa` for code that was changed long ago. RUF100 catches them all.

**How.**

```toml
[tool.ruff.lint]
select = ["RUF100"]    # or include the whole RUF family
```

When RUF100 fires:

```python
import os  # noqa: F401  <-- RUF100: F401 doesn't apply here anymore
```

Either remove the suppression (the simple case) or update the code
(if the suppression was the only thing hiding a real issue).

`mypy` has the equivalent: `warn_unused_ignores = true` (part of
strict mode, PY-012) — flags `# type: ignore[code]` that no longer
suppresses anything.

**When NOT to apply.** Never. RUF100 is pure win. The only "false
positive" is when a suppression is genuinely needed but only on
some Python versions (e.g. an `S301` pickle suppression that only
fires on 3.13+) — in that case use `noqa: code  # version-specific`
with the version comment, and tolerate the false positive on the
non-matching version.
