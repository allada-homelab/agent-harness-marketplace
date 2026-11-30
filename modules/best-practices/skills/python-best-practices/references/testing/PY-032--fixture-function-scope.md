---
type: Best-Practice Rule
title: Default fixtures to `function` scope; use `yield` for teardown
description: Default fixtures to `function` scope; escalate to `session` only for genuinely expensive resources. Use `yield` for teardown, with one state-changing action per fixture; `usefixtures` on a fixture is an error.
tags: [testing]
x-bp-when: pytest
---

**What.** Two related rules:

1. **Default fixture scope is `function`** (the safest). Escalate to `module` or `session` only for genuinely expensive resources (DB connections, Docker containers).
2. **Use `yield` for teardown**, with one state-changing action per fixture, each with its own teardown after its `yield`. Compose them by requesting one fixture from another. A `try/finally` around the `yield` is fine; the `db` example below uses one.

```python
import pytest

# function scope (the default) — fresh per test
@pytest.fixture
def temp_dir(tmp_path):
    return tmp_path  # tmp_path is itself a pytest-builtin fixture

# session scope — expensive resource, shared
@pytest.fixture(scope="session")
def db_engine():
    engine = create_engine(TEST_DSN)
    yield engine        # teardown runs even if tests fail
    engine.dispose()

# function scope — depends on session-scoped fixture
@pytest.fixture
def db_session(db_engine):
    conn = db_engine.connect()
    yield conn
    conn.rollback()
    conn.close()
```

**Why.** Two failure modes:

1. **Aggressive scope causes order-dependent failures.** A
   `session`-scoped fixture that mutates shared state (a temp dir,
   a DB row) leaks across tests. Test order changes (new test
   added, alphabetical order shifts) cause spurious failures that
   are impossible to reproduce in isolation. Function scope is
   immune to this by default.
2. **Teardown after `yield` runs only if the fixture reached its
   `yield`.** A fixture that does three setup steps and then
   yields leaves the first two steps in place when the third one
   raises: "if any of those steps in the setup raise an exception,
   none of the teardown code will run"
   ([fixtures — safe fixture structure](https://docs.pytest.org/en/stable/how-to/fixtures.html#safe-fixture-structure)).
   With one state-changing action per fixture, every fixture that
   reached its `yield` is torn down, so every action that succeeded
   is undone. Teardown still runs when the *test* fails.

**How.**

```python
# Decomposed fixtures — session-scoped expensive setup,
# function-scoped per-test transaction
@pytest.fixture(scope="session")
def db_engine():
    engine = create_engine(TEST_DSN)
    yield engine
    engine.dispose()

@pytest.fixture
def db(db_engine):
    """Per-test transaction that rolls back."""
    conn = db_engine.connect()
    tx = conn.begin()
    try:
        yield conn
    finally:
        tx.rollback()
        conn.close()

# Factory fixture pattern: the factory records what it creates,
# so the fixture can clean it up after the yield
@pytest.fixture
def make_user(db):
    created = []
    def _factory(**kwargs):
        user = User(**kwargs)
        db.add(user)
        created.append(user)
        return user
    yield _factory
    for user in created:
        db.delete(user)   # redundant here (db rolls back); needed without a transaction
```

**`autouse=True`** is a legitimate but easy-to-overuse feature.
Use it for setup that genuinely applies to every test (configuring
logging, seeding a global rng) — not as a hack to avoid declaring
fixture deps.

**`usefixtures` on a fixture is an error.** `@pytest.mark.usefixtures`
on a fixture function fails collection (pytest 9.2.0: `Failed: Marks
cannot be applied to fixtures.`, rc=2). Request the other fixture as
an argument instead.

**When NOT to apply.** When the fixture is genuinely a
constant-time operation (parsing a fixed string, creating a
hardcoded value), `function` scope is overkill — but the cost is
microseconds and the safety is real. Default to `function`; escalate
only when you measure cost.
