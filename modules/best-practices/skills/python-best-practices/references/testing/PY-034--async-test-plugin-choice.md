---
type: Best-Practice Rule
title: "Async tests: pick `pytest-asyncio` *or* `anyio`, not both"
description: "Async tests: pick `pytest-asyncio` (`>=1.0`, dev deps in `[dependency-groups]`) *or* `anyio` and configure one. Don't mix. Default mode is `strict`; the old `event_loop` fixture is removed in 1.x."
tags: [testing, asyncio]
x-bp-when: pytest
---

**What.** Two valid async-test plugins. Pick one; configuring both
with `auto` mode causes conflicts. Note `pytest-asyncio`'s **default
mode is `strict`**, not `auto` — async tests need an explicit
`@pytest.mark.asyncio` unless you set `asyncio_mode = "auto"` (as shown
below). The `event_loop` fixture was **removed in the pytest-asyncio 1.x
line**; customize the loop via the plugin's fixture factories, not by
redefining `event_loop`.

| Plugin | Use when |
|---|---|
| `pytest-asyncio` with `asyncio_mode = "auto"` | Pure asyncio codebase; simplest setup |
| `anyio` plugin (`@pytest.mark.anyio`) | Library code that must work on asyncio AND Trio |

**Why.** Plugin conflict. With both plugins installed and both having `auto` mode active, every `async def test_...` is collected by both; the test runs twice (or fails ambiguously). The error messages are unhelpful (`fixture 'event_loop' not found` or similar).

Context variables are not a reason to pick anyio: on pytest-asyncio 1.5.0
an async fixture and the test it feeds run in the same task, so a
`ContextVar` set in the fixture is visible in the test (checked
2026-11-25).

**How.** Pure asyncio path:

```toml
[tool.pytest]
asyncio_mode = "auto"           # all async test fns auto-marked

[dependency-groups]             # PEP 735 (PY-065)
dev = ["pytest>=9.0", "pytest-asyncio>=1.0"]
```

On `pytest-asyncio>=1.0`, the legacy `event_loop` fixture is removed and
loop scoping is configured via `asyncio_default_fixture_loop_scope` /
`asyncio_default_test_loop_scope`. If migrating from 0.2x, read the
plugin's CHANGELOG for fixture-scope changes.

```python
# async tests just work
async def test_fetch():
    result = await fetch_data()
    assert result.status == "ok"
```

anyio path (library code that must also run on Trio):

```toml
# remove asyncio_mode from pytest config

[dependency-groups]
dev = ["anyio>=4.0", "pytest>=9.0"]
```

```python
import pytest

@pytest.mark.anyio
async def test_fetch():
    result = await fetch_data()
    assert result.status == "ok"

# Run against both backends in a matrix:
@pytest.fixture(params=["asyncio", "trio"])
def anyio_backend(request):
    return request.param
```

**When NOT to apply.** Codebases with no async code don't need
either. Don't add complexity until you have async functions to
test.
