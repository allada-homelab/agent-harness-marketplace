---
type: Best-Practice Rule
title: Register custom markers; `--strict-markers`; strict xfail with `raises=`
description: Register every custom marker in `[tool.pytest]` / `[tool.pytest.ini_options]`. Make every xfail strict with `strict_xfail = true` (`xfail_strict` before pytest 9), and pass `raises=` so unrelated failures are not hidden as XFAIL.
tags: [testing, configuration]
x-bp-when: pytest
---

**What.** Four intertwined rules:

1. Every custom marker (`@pytest.mark.slow`, `@pytest.mark.integration`) must be declared in `[tool.pytest.ini_options].markers`.
2. `--strict-markers` in `addopts` so an unknown marker fails the test run instead of silently passing.
3. Make every xfail strict, so unexpected passes (a test marked xfail that *succeeds*) fail the suite. The preferred way is the config-wide `strict_xfail = true`, which is named `xfail_strict` before pytest 9.0; the old name still works on 9.2.0. `@pytest.mark.xfail(strict=True)` does the same for one test.
4. Pass `raises=<ExceptionType>` to xfail, so a failure for an unrelated reason is reported as a real failure instead of being hidden as XFAIL.

```toml
[tool.pytest.ini_options]
addopts = "--strict-markers"
markers = [
  "slow: marks tests that take >1s",
  "integration: requires external services",
  "smoke: critical-path subset",
]
```

```python
@pytest.mark.xfail(raises=AssertionError, reason="Bug #1234 — fix landing in v2")
def test_known_broken():
    assert buggy_function() == "fixed"   # currently returns "broken"
```

**Why.** Three failure modes:

1. **Typo'd marker runs in every suite.** `@pytest.mark.integartion` (typo) doesn't match `pytest -m integration` (correct), so the test isn't filtered out. It runs in unit-test runs *and* integration runs. Without `--strict-markers`, pytest just emits a warning that nobody reads.
2. **`xfail` without `strict=True` is silent tech debt.** A test marked xfail that starts passing stays marked xfail forever, because pytest reports "XPASS (xfail)" as success. Three months later, when the underlying bug *regresses*, the test fails again — and you've lost the signal that it ever started working. Under `strict_xfail = true`, pytest 9.2.0 reports the pass as `FAILED ... [XPASS(strict)]`.
3. **A bare xfail hides unrelated breakage.** Without `raises=`, any exception counts as the expected failure, so a test that now fails with a `TypeError` from a refactor still reads XFAIL. With `raises=`, "the test will be reported as a regular failure if it fails with an exception not mentioned in `raises`" ([skipping — raises](https://docs.pytest.org/en/stable/how-to/skipping.html#raises-parameter)). On pytest 9.2.0, `xfail(raises=KeyError)` around a `ValueError` reports `FAILED ... ValueError`.

**How.**

```toml
[tool.pytest.ini_options]
addopts = [
  "--strict-markers",
  "--strict-config",       # also good — typos in config fail
]
xfail_strict = true        # spelled strict_xfail on pytest 9.0+
markers = [
  "slow: takes >1s; run with -m slow",
  "integration: needs external services (docker compose up)",
  "smoke: small fast subset for PR gates",
  "skipif_no_gpu: skipped when CUDA not available",
]
```

```python
@pytest.mark.slow
def test_full_corpus_ingestion():
    ...

@pytest.mark.xfail(raises=ZeroDivisionError, reason="bug #4567")
def test_known_broken():
    ...

# pytest -m "not slow"  → skip slow ones
# pytest -m "slow and integration"  → boolean combinations
```

**When NOT to apply.** Built-in markers (`@pytest.mark.skip`,
`@pytest.mark.skipif`, `@pytest.mark.parametrize`,
`@pytest.mark.xfail`) don't need registration — they're built-in.
The rule applies to *custom* markers you introduce.
