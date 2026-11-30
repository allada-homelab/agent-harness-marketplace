---
type: Best-Practice Rule
title: pytest config in `pyproject.toml [tool.pytest.ini_options]`
description: pytest config in `pyproject.toml [tool.pytest]` (native TOML list `addopts` on pytest 9+; `[tool.pytest.ini_options]` on 8.x), never `setup.cfg`. Set `markers`, `testpaths`, and strict flags (`strict_config`, `strict_markers`, `strict_parametrization_ids`, `strict_xfail`); never globally suppress `PytestUnraisableExceptionWarning`.
tags: [testing, configuration]
x-bp-when: pytest
---

**What.** All pytest config lives in `pyproject.toml` under
`[tool.pytest.ini_options]`. Never `setup.cfg` (different parser,
hard-to-track bugs). On pytest 9.0+, the newer `[tool.pytest]`
section with native TOML types is preferred; `[tool.pytest.ini_options]`
remains the safe back-compat form through pytest 8.x. Pytest 9 also adds
`strict = true` — a single mega-option bundling `strict_markers` +
`strict_config` + `strict_parametrization_ids` + `strict_xfail` — prefer
it to spelling those flags out individually in `addopts`, but only with
pytest pinned in the lockfile: "If pytest adds new strictness options in
the future, they will also be enabled in strict mode. Therefore, you
should only enable strict mode if you use a pinned/locked version of
pytest" ([pytest reference — strict](https://docs.pytest.org/en/stable/reference/reference.html#confval-strict)).
An unpinned pytest can otherwise turn a new release into a red suite.
If pytest is not locked, set the four options individually instead:
`strict_config`, `strict_markers`, `strict_parametrization_ids` and
`strict_xfail = true`
([good practices — strict mode](https://docs.pytest.org/en/stable/explanation/goodpractices.html#using-pytest-s-strict-mode)).
The pytest 9 docs show these in a dedicated `pytest.toml` under a
`[pytest]` table; `[tool.pytest]` in `pyproject.toml` is the
equivalent.

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q --strict-markers --strict-config"
markers = [
  "slow: marks tests that hit network or take >1s",
  "integration: requires running services",
]
asyncio_mode = "auto"        # if using pytest-asyncio (PY-034)
filterwarnings = [
  "error",                    # treat warnings as errors by default
  "ignore::DeprecationWarning:third_party_lib.*",
]
```

**Why.** Three failure modes:

1. **`setup.cfg` silently mis-parses list options.** Markers, addopts, and filterwarnings often end up wrong because `setup.cfg`'s parser treats them as strings, not lists. Tests run with broken config and nobody notices.
2. **Multiple config files cause precedence confusion.** pytest looks for `pytest.ini`, `pyproject.toml`, `tox.ini`, `setup.cfg` in that order; whichever wins becomes the source of truth, and the others silently lose. Picking one is the only safe path.
3. **`addopts = --strict-markers`** is the single most important pytest flag — without it, a typo in `@pytest.mark.integartion` silently doesn't filter, so the test runs in every suite. With it, pytest fails with "unknown marker."

**How.** Two real shapes:

```toml
# pytest 8.x — compatible form
[tool.pytest.ini_options]
minversion = "8.0"
testpaths = ["tests"]
addopts = [
  "--strict-markers",
  "--strict-config",
  "-q",
  "--tb=short",
]
markers = [
  "slow: tests that take >1s; run with pytest -m slow",
  "integration: tests requiring external services",
  "smoke: quick subset for PR gating",
]
filterwarnings = [
  "error",
  "ignore::DeprecationWarning:botocore.*",
]
```

```toml
# pytest 9.0+ — native TOML types (typed lists for addopts/markers/filterwarnings), pytest not locked
[tool.pytest]
minversion = "9.0"
testpaths = ["tests"]
addopts = ["-q", "--tb=short"]
strict_markers = true
strict_config = true
strict_parametrization_ids = true
strict_xfail = true
# with pytest locked in uv.lock, `strict = true` replaces the four lines above
```

In `[tool.pytest]` (pytest 9+), `addopts` takes a native TOML list of strings
(not a single shell-split string), and `filterwarnings` keeps `"error"` first
with only narrow, targeted third-party ignores (PY-112) — never globally ignore
`PytestUnraisableExceptionWarning`, which catches leaked resources and errors
inside `__del__`/finalizers.

**When NOT to apply.** Legacy repos still on `pytest.ini` or
`setup.cfg` — migration is straightforward; do it when you have any
reason to touch test config.
