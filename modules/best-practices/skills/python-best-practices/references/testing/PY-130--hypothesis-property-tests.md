---
type: Best-Practice Rule
title: Use `hypothesis` property-based tests for parsers, serializers, and invariants
description: Use `hypothesis` property-based tests for parsers, serializers, round-trips, and stateful invariants, with a deterministic CI profile.
tags: [testing, input-validation]
x-bp-when: pytest
---

**What.** Complement example-based `@pytest.mark.parametrize` tests (PY-031)
with [`hypothesis`](https://hypothesis.readthedocs.io/) property-based tests
whenever code has algebraic or structural invariants — round-trip
parsers/serializers, normalization, state machines, boundary arithmetic, or
custom codecs — and register an explicit `ci` profile with `derandomize=True`
(or print/save seeds) so CI runs are reproducible and bounded in time.

**Why.** Hand-picked examples test only the edge cases the author thought of.
Parsers, encoders, date/money math, and filters routinely break on empty
strings, lone surrogates, NUL bytes, extreme floats (`NaN`/`inf`), duplicate
keys, or ordering edge cases. Hypothesis generates hundreds of inputs across
those spaces and **shrinks** any failure to the minimal counterexample (e.g.,
`""` or `"\x00"`), which you can then pin permanently with `@example(...)`.
Without a dedicated CI profile, default settings can cause flaky deadline
failures on slow runners or non-reproducible random seeds.

**How.**

```python
# tests/conftest.py — configure deterministic CI profile
import os
from hypothesis import settings

settings.register_profile(
    "ci",
    max_examples=200,
    derandomize=True,          # deterministic input sequence per CI run
    deadline=None,             # avoid runner-jitter deadline flakes
    print_blob=True,           # prints `@reproduce_failure` snippet on failure
)
settings.register_profile("dev", max_examples=50)
settings.load_profile(os.getenv("HYPOTHESIS_PROFILE", "ci" if os.getenv("CI") else "dev"))
```

```python
# tests/test_codec.py — round-trip invariant + pinned regression example
from hypothesis import example, given, strategies as st
from mypkg.codec import decode, encode

@given(st.dictionaries(st.text(), st.one_of(st.integers(), st.text(), st.none())))
@example({})                   # pin known edge cases alongside generated inputs
def test_encode_decode_roundtrip(payload: dict[str, int | str | None]) -> None:
    assert decode(encode(payload)) == payload
```

Do not commit `.hypothesis/` (add it to `.gitignore`); pin every discovered
regression explicitly with `@example(...)` so it stays covered permanently.

**When NOT to apply.** Thin CRUD glue, pure UI/routing wiring, or tests whose
only behavior is hitting an external API/database where generating hundreds of
inputs is slow and tests no invariant. Keep those as fast example-based unit
or integration tests.
