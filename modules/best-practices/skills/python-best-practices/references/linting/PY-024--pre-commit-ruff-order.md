---
type: Best-Practice Rule
title: "pre-commit hook order: `ruff` (--fix) before `ruff-format`"
description: "pre-commit hook order: `ruff` (with `--fix` and `--force-exclude`) **before** `ruff-format`; align local vs remote hooks with `REPO-001`."
tags: [linting, formatting, ci]
x-bp-when: ruff
---

**What.** When configuring ruff in pre-commit, put `ruff-check` (the
linter) *before* `ruff-format` (the formatter). In projects that lock `ruff`
in `uv.lock`, prefer `repo: local` hooks (per [REPO-001](../../../repo-best-practices/references/hooks-and-bots/REPO-001--pre-commit-config-artifact.md))
passing `--force-exclude` (PY-103) so local commits and CI run the exact same
ruff version; when using `ruff-pre-commit` instead, pin `rev` by full SHA:

```yaml
# .pre-commit-config.yaml — preferred when ruff is locked in the project (REPO-001)
repos:
  - repo: local
    hooks:
      - id: ruff-check
        name: ruff (lint + fix)
        entry: uv run ruff check --force-exclude --fix --exit-non-zero-on-fix
        language: system
        types_or: [python, pyi]
      - id: ruff-format
        name: ruff (format)
        entry: uv run ruff format --force-exclude
        language: system
        types_or: [python, pyi]
```

**Why.** Lint fixes can produce output that needs reformatting:

- `--fix` may unwrap a multi-line function call after removing an unused argument.
- `--fix` may inline a one-line `if/else` that was previously multi-line.
- Import sorting (the `I` family) reorders imports, which can change blank-line patterns.

If `ruff-format` runs first, then `ruff --fix` modifies code, the
file is left in an unformatted state — committed, then the *next*
pre-commit run reformats it. You get noisy commits.

Running lint with `--fix` first, then format, produces a single
clean state per commit.

**How.** For repos without a locked local `ruff` (or when you prefer an
isolated pre-commit environment), use `ruff-pre-commit` pinned to a full commit
SHA (`pre-commit autoupdate --freeze` writes the `# frozen: vX.Y.Z` form; the
official hooks already pass `--force-exclude`):

```yaml
# .pre-commit-config.yaml — remote ruff-pre-commit alternative
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: <40-char-commit-sha>  # frozen: v0.17.3
    hooks:
      - id: ruff-check
        name: ruff (lint + fix)
        args: [--fix, --exit-non-zero-on-fix]
      - id: ruff-format
        name: ruff (format)
```

`ruff-check` is the hook id the
[ruff-pre-commit README](https://github.com/astral-sh/ruff-pre-commit) uses
today. Pinning `rev` to the full commit SHA prevents a moved tag from changing
what runs (see [REPO-001](../../../repo-best-practices/references/hooks-and-bots/REPO-001--pre-commit-config-artifact.md)).

`--exit-non-zero-on-fix` makes pre-commit fail when ruff *does*
fix something — forcing you to re-stage the fixed file. Without it,
pre-commit succeeds and the fix is silently ungrouped from the
commit.

For projects without pre-commit, the same order in a Makefile:

```makefile
.PHONY: lint
lint:
	ruff check . --fix
	ruff format .
```

In CI, you typically want `--check` mode (fail without fixing):

```yaml
- run: uv run ruff check .
- run: uv run ruff format --check .
```

**When NOT to apply.** Single-step workflows where only one of
lint/format runs — no ordering issue. The rule applies when you
have both hooks active.
