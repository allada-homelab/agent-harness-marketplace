---
type: Best-Practice Rule
title: Recommended ruff rule selection + `target-version`
description: "Recommended ruff rule selection: start with `E, W, F, B, I, UP, S, SIM, RUF` (an explicit `select` replaces ruff's default set), then the bug finders in PY-094. Declare `requires-python` so ruff infers `target-version`; set it explicitly under `--config ruff.toml` or when no `requires-python` exists."
tags: [linting, configuration]
x-bp-when: ruff
generated: {by: "agent:claude-code", at: "2026-12-30T20:33:20.373353Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:31:36.408547Z", x-bp-against: "ruff 0.17.8 (9c57bfb5156c), ruff 0.17.3 (live)"}
---

**What.** With no `select`, ruff 0.17 runs its default set: the
`correctness`, `suspicious`, `complexity`, `performance` and `style`
categories (407 rules on 0.17.3, including bugbear's `B006`, `I001`
and many `UP`, `SIM` and `RUF` rules). The `formatting`, `pedantic`
and `restriction` categories stay off. If you use `ruff format`, leave
`formatting` off or pick only rules beyond the formatter, and pick
`pedantic` and `restriction` rules one by one. Ruff 0.17.8 removed the
`security` category: `--select security` fails with `Unknown rule
selector` (rc=2), and under `--preview` it only warns and enables
nothing (rc=0), so a config that copied the old advice silently lints
nothing for security. Select the flake8-bandit rules with `S`. An explicit `select`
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

PY-094 has the full recommended list: these families plus `ASYNC`, `DTZ`,
`PLE` and single rules that find faults.

**Why.** Each family catches a different class of real bug:

- **`B` (bugbear)** — catches `def foo(x=[])` (mutable default arg), a call as a default that runs only once (`B008`), and other footguns. The single highest-value family to select in full. It includes `B905`: `zip()` of two or more iterables needs an explicit `strict=True` (or `strict=False` when unequal lengths are intended), because by default `zip` silently truncates to the shortest input.
- **`I` (isort)** — sorted, grouped imports. Reduces merge conflicts in import blocks.
- **`UP` (pyupgrade)** — `Union[X, Y]` → `X | Y`, `typing.List` → `list`, `super(MyClass, self)` → `super()`. Enforces PY-010 mechanically.
- **`S` (bandit)** — flags `pickle.loads`, `eval`, `subprocess` with `shell=True` (`S602`), hardcoded passwords. Real security wins. Ignore `S603`: it reports each call with a variable in its arguments, the safe ones included.
- **`SIM` (simplify)** — flags redundant `if/else` patterns. Mostly cosmetic but reduces code volume.
- **`RUF`** — ruff-specific rules including `RUF100` (unused noqa, see PY-025).

`UP` rules suggest syntax for the configured Python floor, so ruff must
know it. With no `target-version` set, ruff infers it from
`requires-python` in a nearby `pyproject.toml`
([Inferring the Python version](https://docs.astral.sh/ruff/configuration/#inferring-the-python-version)).
The inference fails or drifts in three cases:

- A config passed directly with `--config ruff.toml` gets no inference.
  (`--config pyproject.toml` still reads its own `requires-python`.)
- No config found at all. Ruff then reads the nearest ancestor
  `pyproject.toml` of the working directory, so the result depends on
  where ruff runs.
- PEP 723 scripts. Stable ruff ignores a script's `# /// script`
  metadata, so a script whose `requires-python` is above the project
  floor is linted at the project's `target-version`. Observed on ruff
  0.17.8: a `type` alias in a `requires-python = ">=3.12"` script inside
  a `>=3.11` project reported `invalid-syntax`. Give such scripts a
  stable `per-file-target-version = {"scripts/*.py" = "py312"}` entry,
  which cleared the error. Ruff honors the script's `requires-python`
  (ahead of `target-version` and `per-file-target-version`), and its
  inline `[tool.ruff]` table, only with top-level `[tool.ruff] preview =
  true` or `--preview`; the lint-scoped preview PY-094 recommends does
  not enable it (observed: `lint.preview = true` still reported
  `invalid-syntax`). Don't turn on top-level preview for this (PY-094).
  Under preview an inline `[tool.ruff]` table replaces the project's
  lint and format settings, even when empty.
  Source: https://github.com/astral-sh/ruff/blob/9c57bfb5156c57d704518ceee4fbbc39545a5ace/docs/configuration.md
  > The inline table replaces the project's lint and format settings for the script,
  > even if the table is empty.

With neither `target-version` nor `requires-python`, ruff 0.17.3
assumes Python 3.11. It then suggests 3.10+ syntax such as `X | None`
(`UP045`) for code that must still run on 3.9. Always declare
`requires-python`. Set `target-version` explicitly when ruff runs with
`--config ruff.toml`, or when no `pyproject.toml` declares
`requires-python`.

**How.** The config above is a good starting point. Tune as needed:

```toml
[tool.ruff.lint]
# select: as above
ignore = [
  "E501",     # let formatter handle line length (ruff format wraps long lines)
  "S603",     # reports safe subprocess calls too; S602 still finds shell=True
  "S104",     # binding to 0.0.0.0 is OK in container apps
  "SIM108",   # ternary if/else — sometimes if/else reads better
]
```

**Families to consider but NOT enable by default:**

- **`PL` (Pylint port)** — Mostly style and size limits. Take `PLE` as a whole and the single `PLW` and `PLR` codes in PY-094, such as `PLW1510` (`subprocess.run` without `check=`). Skip `PLR2004` (magic value comparison): it reports a great deal and finds almost no faults.
- **`ANN` (flake8-annotations)** — Requires type annotations everywhere. The right tool for this is a strict type checker (PY-012), not the linter. With one that does not report missing annotations, such as `ty`, take the six codes in PY-094.
- **`D` (pydocstyle)** — Requires docstrings everywhere. Heavy-handed; enable only if your project genuinely requires this discipline.
- **`COM` (commas)** — Argues with the formatter. Skip.
- **`TC` (flake8-type-checking, renamed from `TCH` in ruff 0.8)** — Moves type-only imports into `if TYPE_CHECKING:` blocks automatically (PY-014). Most useful on Python 3.14+ projects that don't carry `from __future__ import annotations`; when that future import *is* present it can produce false positives (ruff#15681). PY-094's list has it. Ignore it for files whose annotations a framework reads at run time, such as FastAPI dependencies (PY-022).

**When NOT to apply.** Existing projects with their own rule
selection — don't reset to the recommended list and create thousands
of new violations. Adopt incrementally: enable one new family at a
time, fix the violations, commit, move to the next.
