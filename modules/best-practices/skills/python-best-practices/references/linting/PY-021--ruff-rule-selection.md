---
type: Best-Practice Rule
title: Recommended ruff rule selection + `target-version`
description: "Recommended ruff rule selection: `E, W, F, B, I, UP, S, SIM, RUF` (an explicit `select` replaces ruff's default set). Declare `requires-python` so ruff infers `target-version`; set it explicitly under `--config ruff.toml` or when no `requires-python` exists."
tags: [linting, configuration]
x-bp-when: ruff
---

**What.** With no `select`, ruff 0.17 runs its default set: the
`correctness`, `suspicious`, `complexity`, `performance` and `style`
categories (407 rules on 0.17.3, including bugbear's `B006`, `I001`
and many `UP`, `SIM` and `RUF` rules). The `security`, `formatting`,
`pedantic` and `restriction` categories stay off. An explicit `select`
replaces that default set entirely (`select = ["F"]` enables 43 rules
on 0.17.3), so the list must name every family you want. A sensible
baseline for new projects:

```toml
[tool.ruff]
target-version = "py311"     # UP rules respect this; inferred from requires-python when omitted

[tool.ruff.lint]
select = [
  "E",     # pycodestyle errors
  "W",     # pycodestyle warnings
  "F",     # Pyflakes (unused imports, undefined names)
  "B",     # flake8-bugbear (common bugs: mutable default args, etc.)
  "I",     # isort (import order)
  "UP",    # pyupgrade (modernize syntax)
  "S",     # flake8-bandit (security)
  "SIM",   # flake8-simplify
  "RUF",   # Ruff-specific
]
```

**Why.** Each family catches a different class of real bug:

- **`B` (bugbear)** — catches `def foo(x=[])` (mutable default arg), `except:` (bare except), `assert isinstance` discipline, and other footguns. The single highest-value family to select in full. It includes `B905`: `zip()` of two or more iterables needs an explicit `strict=True` (or `strict=False` when unequal lengths are intended), because by default `zip` silently truncates to the shortest input.
- **`I` (isort)** — sorted, grouped imports. Reduces merge conflicts in import blocks.
- **`UP` (pyupgrade)** — `Union[X, Y]` → `X | Y`, `typing.List` → `list`, `super(MyClass, self)` → `super()`. Enforces PY-010 mechanically.
- **`S` (bandit)** — flags `pickle.loads`, `eval`, `subprocess(shell=True)`, hardcoded passwords. Real security wins.
- **`SIM` (simplify)** — flags `if x == True:` → `if x:`, redundant `if/else` patterns. Mostly cosmetic but reduces code volume.
- **`RUF`** — ruff-specific rules including `RUF100` (unused noqa, see PY-025).

`UP` rules suggest syntax for the configured Python floor, so ruff must
know it. With no `target-version` set, ruff infers it from
`requires-python` in a nearby `pyproject.toml`
([Inferring the Python version](https://docs.astral.sh/ruff/configuration/#inferring-the-python-version)).
The inference fails or drifts in two cases:

- A config passed directly with `--config ruff.toml` gets no inference.
  (`--config pyproject.toml` still reads its own `requires-python`.)
- No config found at all. Ruff then reads the nearest ancestor
  `pyproject.toml` of the working directory, so the result depends on
  where ruff runs.

With neither `target-version` nor `requires-python`, ruff 0.17.3
assumes Python 3.11. It then suggests 3.10+ syntax such as `X | None`
(`UP045`) for code that must still run on 3.9. Always declare
`requires-python`. Set `target-version` explicitly when ruff runs with
`--config ruff.toml`, or when no `pyproject.toml` declares
`requires-python`.

**How.** The config above is a good starting point. Tune as needed:

```toml
[tool.ruff.lint]
select = [...as above...]
ignore = [
  "E501",     # let formatter handle line length (ruff format wraps long lines)
  "S104",     # binding to 0.0.0.0 is OK in container apps
  "SIM108",   # ternary if/else — sometimes if/else reads better
]
```

**Families to consider but NOT enable by default:**

- **`PL` (Pylint port)** — Hundreds of rules with many false positives for typical projects. Enable selectively: maybe `PLR2004` (magic value comparison) and `PLW1641` (eq without hash) but not the whole family.
- **`ANN` (flake8-annotations)** — Requires type annotations everywhere. The right tool for this is `mypy --strict` (PY-012), not the linter.
- **`D` (pydocstyle)** — Requires docstrings everywhere. Heavy-handed; enable only if your project genuinely requires this discipline.
- **`COM` (commas)** — Argues with the formatter. Skip.
- **`DTZ` (flake8-datetimez)** — Flags naive `datetime` constructions (`datetime.now()`, `datetime.utcnow()`, naive `fromtimestamp`, etc.). Pairs directly with PY-073 (timezone-aware datetimes). Enable on projects that handle timestamps across system boundaries (databases, APIs, logs); it's noisy for pure-internal scripts where every datetime is constructed from a single source. Treat as opt-in per project, not part of the default set.
- **`TC` (flake8-type-checking, renamed from `TCH` in ruff 0.8)** — Moves type-only imports into `if TYPE_CHECKING:` blocks automatically (PY-014). Most useful on Python 3.14+ projects that don't carry `from __future__ import annotations`; when that future import *is* present it can produce false positives (ruff#15681). Considered opt-in, not part of the default set.

**When NOT to apply.** Existing projects with their own rule
selection — don't reset to the recommended list and create thousands
of new violations. Adopt incrementally: enable one new family at a
time, fix the violations, commit, move to the next.
