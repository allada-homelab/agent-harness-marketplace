---
type: Best-Practice Rule
title: Coverage gate in `pyproject.toml [tool.coverage.report]`
description: Coverage gate in `pyproject.toml [tool.coverage.report] fail_under = N` with `branch = true`. Treat 80% as a starting heuristic, not a magic number.
tags: [testing, ci]
---

**What.** Configure coverage threshold in `pyproject.toml` so the
gate runs locally too (not just in CI), and enable branch coverage
(more honest than line coverage):

```toml
[tool.coverage.report]
fail_under = 85
show_missing = true
exclude_lines = [
  "pragma: no cover",
  "if TYPE_CHECKING:",
  "raise NotImplementedError",
  "if __name__ == .__main__.:",
]

[tool.coverage.run]
branch = true                    # check both branches of if/else
source = ["src/mypackage"]
omit = [
  "*/migrations/*",
  "src/mypackage/_generated.py",
]
```

**Why.** Three reasons:

1. **CI-only gates are easy to game.** A developer can push code with no tests, run "skip coverage" locally, and have it be CI's problem. When the gate runs locally (via `pytest --cov` reading the same config), developers see the impact during dev.
2. **Branch coverage exposes happy-path bias.** A function with `if x: return Y else: return Z` reports 100% line coverage even when tests only exercise one branch. Branch coverage flags the other branch as uncovered.
3. **`exclude_lines` keeps the metric honest.** `if TYPE_CHECKING:` blocks never run at runtime — they're always 0% line coverage and shouldn't count. Same for `NotImplementedError` placeholders and `if __name__ == "__main__":` entrypoints.

**Don't treat the number as magic.** A 95%-covered module with 0%
coverage on the actual error-handling code is worse than 75%
coverage that hits both the happy path and the error path. Treat
the gate as a floor, not a ceiling.

**How.**

```toml
[tool.coverage.run]
branch = true
source = ["src/mypackage"]
parallel = true                  # if running with pytest-xdist
omit = [
  "src/mypackage/__main__.py",
  "src/mypackage/_version.py",
]

[tool.coverage.report]
fail_under = 85
show_missing = true
skip_covered = true              # don't list 100%-covered files in report
exclude_lines = [
  "pragma: no cover",
  "if TYPE_CHECKING:",
  "raise NotImplementedError",
  "if __name__ == .__main__.:",
  "\\.\\.\\.",                   # ellipsis in Protocols / abstract methods
]
```

```bash
# Local — gate enforced
uv run pytest --cov

# In CI — same config, plus reports
uv run pytest --cov --cov-report=xml --cov-report=term-missing
```

**When NOT to apply.** Brand new projects with <100 lines of code
— coverage metrics are noisy at small sizes. Set the gate once you
have meaningful surface area. Single-script tooling doesn't need a
coverage gate either.
