---
type: Best-Practice Rule
title: Use `ruff` for both lint and format; drop `black`, `isort`, `flake8`, `pyupgrade`
description: Use `ruff` for both linting and formatting; drop `black`, `isort`, `flake8`, `pyupgrade`. Keep `mypy` / `pyright` (ruff isn't a type checker).
tags: [linting, formatting]
---

**What.** `ruff` and `ruff format` together cover what was
historically four tools. Remove all four from dev dependencies; keep
type checkers (`mypy` / `pyright`) — ruff is not a type checker.

**Why.** Three concrete wins:

1. **Speed.** Ruff is written in Rust and runs ~10-100x faster than the Python-implemented equivalents. On large codebases the difference is "instant" vs. "go get coffee."
2. **Single config.** One `[tool.ruff]` block in `pyproject.toml` instead of four tool sections that mutually contradict each other (black says 88 chars, flake8's `E501` defaults to 79, isort and black argue about import order).
3. **No format/lint conflicts.** Running `black` and `ruff format` together (or `isort` and ruff's `I` rules) produces a diff loop where each tool undoes the other's changes. Pick ruff for both; the conflict disappears.

The trap: people install ruff but keep black/isort "just in case."
This is the worst-of-both — you pay for two formatters, you get
format conflicts.

**How.**

```bash
# Remove the old tools
uv remove --dev black isort flake8 pyupgrade

# Add ruff
uv add --dev ruff
```

```toml
# pyproject.toml — minimum viable ruff config
[tool.ruff]
line-length = 88
target-version = "py311"

[tool.ruff.lint]
select = [
  "E", "W", "F",        # pycodestyle + Pyflakes (baseline)
  "B",                   # bugbear
  "I",                   # isort
  "UP",                  # pyupgrade
  "S",                   # flake8-bandit (security)
  "SIM",                 # simplify
  "RUF",                 # ruff-specific
]                        # PY-094 has the full recommended list
ignore = ["S603"]        # reports safe subprocess calls too (PY-094)

[tool.ruff.lint.per-file-ignores]
"tests/**/*.py" = ["S101", "S607"]   # only in tests; keep both on in src (PY-022)

[tool.ruff.format]
quote-style = "double"
```

```bash
# Daily workflow
ruff check . --fix       # lint with auto-fix
ruff format .            # format
```

**When NOT to apply.** Plugins. Some flake8 plugins
(`flake8-mypy`, `flake8-typing-imports`) have no ruff equivalent.
If your project depends on one of those, keep flake8 *only for that
plugin*. Don't keep flake8 for "general linting" — ruff covers that.
