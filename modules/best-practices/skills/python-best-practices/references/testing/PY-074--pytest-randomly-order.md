---
type: Best-Practice Rule
title: Add `pytest-randomly` to detect order-dependent tests
description: Add `pytest-randomly` (in `[dependency-groups]`) to shuffle test order per run and detect order-dependent tests; pairs with function-scope fixtures (PY-032).
tags: [testing]
x-bp-when: pytest
---

**What.** Add [`pytest-randomly`](https://pypi.org/project/pytest-randomly/)
to dev dependencies. It shuffles test order each run, prints the
seed it used, and lets you reproduce any failure with that seed.

```toml
[dependency-groups]
dev = ["pytest>=9", "pytest-randomly"]
```

```
$ pytest
Using --randomly-seed=2718281828
...
```

Reproduce a CI failure locally:

```
$ pytest --randomly-seed=2718281828
$ pytest --randomly-seed=last        # replay the last local run's seed
```

**Why.** Order-dependent tests are a silent killer:

1. **They pass in CI on the order CI happens to run them, then break the moment someone adds a new test in alphabetical sort position.** The new test was completely unrelated; the *real* problem was that `test_a` left state in a module global that `test_b` happened to read in the order they ran. Without randomization, this hides for months.
2. **They're invisible without active detection.** Function-scope fixtures (PY-032) and proper teardown *prevent* most order dependencies — but enforcement is opt-in. Randomization is the **detection** side: if your tests pass under random order across many seeds, they're genuinely independent. If they fail, you've found real coupling.
3. **CI reproduction is solved.** Without a seed, "the test failed once in CI but passes locally" is a debugging nightmare. With pytest-randomly, CI prints the seed in the test header; copying it into `--randomly-seed=...` reproduces deterministically.

Pair with PY-032 (function-scope fixtures): function-scope is the
*prevention*; pytest-randomly is the *detection*. Together they
keep test isolation honest. Pair also with PY-033 (xfail strict +
strict-markers) — same family of "make tests tell the truth about
themselves."

**How.**

```toml
[dependency-groups]
dev = ["pytest>=9", "pytest-randomly"]

[tool.pytest]
strict_markers = true
strict_config = true
# pytest-randomly auto-activates; no extra config needed
```

```bash
# Normal run — new shuffle each time, seed printed in header
pytest

# Reproduce a specific run
pytest --randomly-seed=2718281828

# Reproduce the last local run
pytest --randomly-seed=last

# Disable shuffling for a specific debugging session
pytest -p no:randomly
```

If a test genuinely *must* run in a specific order (e.g. it depends
on a module-import side effect that only happens once), express
that with a fixture (`autouse=True` setup, conftest-level
initialization) rather than relying on order. The whole point of
the rule is to *prevent* that pattern from sneaking in undetected.

**When NOT to apply.** Two narrow cases:

1. **Doctests or notebook-style tests** where ordering reflects an intentional narrative (rare in modern Python; usually doctest examples are independent). For those, run them with `-p no:randomly` in their own pytest invocation.
2. **Tightly coupled smoke tests for an integration script** — sometimes a 5-step "create → fetch → modify → re-fetch → delete" test is intentionally sequential. Express that as **one** test with multiple steps in the body, not five separate `test_step1`, `test_step2`, ... functions that secretly depend on each other.
