---
type: Best-Practice Rule
title: Pass `--force-exclude` when a hook or script hands ruff explicit file paths
description: Pass `--force-exclude` (or set `force-exclude = true`) when a local hook or script hands ruff explicit file paths; otherwise excluded generated/vendored files get linted and reformatted.
tags: [linting, ci]
x-bp-when: ruff
---

**What.** Any hook or script that passes ruff a list of file paths,
rather than a directory, runs `ruff check --force-exclude` and
`ruff format --force-exclude`. You can instead set
`force-exclude = true` under `[tool.ruff]`.

**Why.** Ruff always analyzes a file passed to it directly, even when
that file matches `exclude` or `extend-exclude`, unless
`force-exclude` is on
([Python file discovery](https://docs.astral.sh/ruff/configuration/#python-file-discovery)).
A `repo: local` pre-commit hook, lint-staged, or
`git diff --name-only | xargs ruff check` passes every changed file by
name. Excluded generated or vendored files then get linted, or
reformatted in place. On ruff 0.17.3, with `extend-exclude = ["gen"]`,
`ruff check gen/a.py` reported `F401` in the excluded file. With
`--force-exclude` it printed
`warning: No Python files found under the given path(s)` and exited 0.

**How.**

```yaml
# .pre-commit-config.yaml — a local hook
repos:
  - repo: local
    hooks:
      - id: ruff-check
        name: ruff check
        entry: uv run ruff check --force-exclude --fix
        language: system
        types_or: [python, pyi]
```

```bash
git diff --name-only --diff-filter=d -- '*.py' | xargs ruff check --force-exclude
```

**When NOT to apply.** The official
[ruff-pre-commit](https://github.com/astral-sh/ruff-pre-commit) hooks
(`ruff-check`, `ruff-format`) already put `--force-exclude` in their
`entry`. Commands that pass a directory (`ruff check .`) apply
`exclude` during discovery and don't need it.
