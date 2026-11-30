---
type: Best-Practice Rule
title: Add `pytest-xdist` for parallel runs once the suite is order-independent
description: Add `pytest-xdist` (`-n auto`) for parallel runs once the suite passes reliably under random order.
tags: [testing, performance]
x-bp-when: pytest
---

**What.** `pytest-xdist` with `-n auto` distributes tests across all CPU
cores, cutting wall-clock time on large suites. It requires genuinely
isolated tests — no shared mutable files, no `tmp_path` races.

**Why.** A large serial suite is a CI bottleneck. xdist parallelizes it,
but only safely once tests don't depend on execution order or shared
state — so it pairs with function-scope fixtures (PY-032) and
`pytest-randomly` (PY-074), which surface hidden ordering deps. Add
`parallel = true` under `[tool.coverage.run]` when combining with
coverage.

**How.**

```bash
pytest -n auto                 # one worker per core
```

```toml
[tool.coverage.run]
parallel = true                # required when measuring coverage under xdist
```

**When NOT to apply.** Small suites where worker startup outweighs the
saving. And don't reach for xdist to paper over flakiness — if tests fail
under random order (PY-074), fix the isolation first; parallelism only
makes hidden coupling fail more confusingly.
