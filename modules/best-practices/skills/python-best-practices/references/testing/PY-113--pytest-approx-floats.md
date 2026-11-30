---
type: Best-Practice Rule
title: Compare floats in tests with `pytest.approx`, not `==`
description: Compare computed floats with `pytest.approx` (or `math.isclose`), never `==`.
tags: [testing]
x-bp-when: pytest
---

**What.** Assertions on computed floating-point values use
`pytest.approx` (or `math.isclose`), never `==`. `pytest.approx` also
compares lists and dicts of floats element by element.

**Why.** pytest's flaky-tests guide names floating-point comparison as
a cause of overly strict assertions and points to `pytest.approx`
([flaky tests](https://docs.pytest.org/en/stable/explanation/flaky.html)).
A result that is correct to the last few bits fails `==`. Because it
depends on operation order, it can change with the platform or a
harmless refactor. On Python 3.15.2 with pytest 9.2.0,
`assert 0.1 + 0.2 == 0.3` fails and
`assert 0.1 + 0.2 == pytest.approx(0.3)` passes.

**How.**

```python
import pytest

def test_mean():
    assert mean([0.1, 0.2]) == pytest.approx(0.15)

def test_vector():
    assert scale([0.1, 0.2], 3) == pytest.approx([0.3, 0.6])

def test_tight():
    assert integrate(f, 0, 1) == pytest.approx(1 / 3, rel=1e-9)   # set the tolerance the quantity needs
```

**When NOT to apply.** Values that are exact by construction:
integers, `Decimal`, `Fraction`, a float parsed from a string and
compared with the same literal, or a sentinel such as `0.0` or `inf`
that the code returns unchanged. For those, `==` is the correct and
stricter check.
