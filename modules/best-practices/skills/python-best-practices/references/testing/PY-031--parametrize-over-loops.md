---
type: Best-Practice Rule
title: Always `@pytest.mark.parametrize` over for-loops
description: Always `@pytest.mark.parametrize` over for-loops in test bodies — separate test IDs, every case runs, individually runnable. Values are passed without copying, so never mutate them in the test.
tags: [testing]
x-bp-when: pytest
---

**What.** When testing the same logic across multiple input/output
pairs, use `@pytest.mark.parametrize`, not a for-loop inside the
test body.

```python
# RIGHT
@pytest.mark.parametrize("x,expected", [
    (0, 0),
    (1, 1),
    (-1, 1),
    pytest.param(2**31, 2**31, id="large"),
    pytest.param(-1, 1, id="negative", marks=pytest.mark.xfail(reason="bug #123")),
])
def test_abs(x, expected):
    assert abs(x) == expected
```

**Why.** Four concrete failures from for-loops:

1. **Stops at the first failure.** A for-loop hits `assert` and stops; the next 5 cases aren't checked. With parametrize, each case is its own test — they all run and all report independently.
2. **Can't be run individually.** `pytest tests/test_abs.py::test_abs[case3]` doesn't work with loops. With parametrize, each case has a generated test ID you can target.
3. **Per-case markers.** Want to xfail one specific case? With a loop, you put `if x == -1: pytest.xfail(...)` inside the body — ugly and easy to miss. With `pytest.param(..., marks=...)`, each case carries its own marks declaratively.
4. **Parametrize does not copy values.** "Parameter values are passed as-is to tests (no copy whatsoever)" ([parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html)): a list or dict parameter that one case mutates leaks into later cases, exactly as in a loop. On pytest 9.2.0, two cases sharing one list that each append and assert `len == 1` give `1 failed, 1 passed`. Never mutate a parameter value in the test body; copy it first or build the value inside the test.

**How.**

```python
# Basic
@pytest.mark.parametrize("input,expected", [
    ("foo", 3),
    ("hello", 5),
    ("", 0),
])
def test_len(input, expected):
    assert len(input) == expected

# Per-case IDs and marks
@pytest.mark.parametrize("path", [
    pytest.param("/tmp", id="absolute"),
    pytest.param("~/dir", id="home", marks=pytest.mark.skipif(WIN, reason="POSIX")),
    pytest.param(".", id="cwd"),
])
def test_resolve(path):
    ...

# Multi-axis: cartesian product
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
@pytest.mark.parametrize("strict", [True, False])
def test_decode(encoding, strict):
    # 2 × 2 = 4 test invocations
    ...

# Generated from a list
@pytest.mark.parametrize("case", [
    Case(input="a", expected=1),
    Case(input="b", expected=2),
], ids=lambda c: c.input)
def test_from_dataclass(case):
    ...
```

**When NOT to apply.** A single test that needs to *demonstrate*
sequential operations (state machine, multi-step flow). For those,
the test body is procedural by nature, not a series of independent
cases. Parametrize is for *independent* repetitions.
