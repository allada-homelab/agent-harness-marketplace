---
type: Best-Practice Rule
title: Swap dependencies with `app.dependency_overrides`, not monkeypatching
description: Swap dependencies with `app.dependency_overrides` restored in `try/finally` (or via `create_app`), not monkeypatching.
tags: [testing]
x-bp-when: tests
---

**What.** Replace dependencies in tests via
`app.dependency_overrides[get_db] = override_get_db`. Always restore or
clear overrides inside a `try/finally` block (or build a fresh app per
test with `create_app(test_settings)`, FAPI-099) so a failing test never
leaks overrides into subsequent tests.

**Why.** `unittest.mock.patch` on a dependency function patches a name,
but FastAPI captured the original callable by identity at route-definition
time — the patch may not intercept the reference FastAPI actually calls,
so the test silently runs against the real database. `dependency_overrides`
is the framework's supported, identity-correct substitution point.
Clearing outside `finally` leaks the override whenever a test raises.

**How.**

```python
@pytest.fixture
def client(app: FastAPI, test_session: AsyncSession) -> Iterator[TestClient]:
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: test_session
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides = previous
```

**When NOT to apply.** Code that isn't wired through FastAPI's dependency
system (a plain module function with no `Depends`) — there's nothing to
override, so a normal fixture or `monkeypatch` is appropriate.
