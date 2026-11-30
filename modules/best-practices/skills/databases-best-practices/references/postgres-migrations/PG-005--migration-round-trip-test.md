---
type: Best-Practice Rule
title: Test each migration's upgrade → downgrade → upgrade round trip against the real Postgres image
description: Test each migration's upgrade → downgrade → upgrade round trip against the real Postgres image (bounding around irreversible `PG-016` enum revisions).
tags: [migrations, testing]
x-bp-when: alembic
---

**What.** A test creates an empty database on a testcontainers Postgres
running the same digest-pinned image as the deployment (note PG ≤17 vs 18+
mount paths in
[COMPOSE-013](../../../containers-best-practices/references/compose/COMPOSE-013--postgres-data-volume-path.md)).
It upgrades to `head`, asserts every table in `Base.metadata.tables`
exists, downgrades to `base` (or to the newest irreversible revision such
as a PG-016 enum addition), and upgrades back to `head`.

**Why.** `downgrade()` is code nobody runs until they need a rollback,
which is the worst time to find out it's broken. Upgrading again after
the downgrade proves the downgrade removed everything the upgrade
created: a leftover index, type or constraint makes the second upgrade
fail. It runs on real Postgres because DDL behaviour differs between
databases.

Source: <https://github.com/sqlalchemy/alembic/blob/rel_1_20_0/docs/build/tutorial.rst>

> Typically, ``upgrade()`` is required while ``downgrade()`` is only needed if down-revision capability is desired, though it's probably a good idea.
> — Alembic 1.20.0 docs

**How.** `fresh_database` is a fixture yielding a sync-compatible `URL`
of a newly created, empty database; `env.py` reads the URL from
`config.attributes["url"]` (PG-003):

```python
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, inspect

from app.models import Base

ROOT = Path(__file__).resolve().parents[1]


def alembic_config(url: URL) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["url"] = url
    return config


def table_names(url: URL) -> set[str]:
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            return set(inspect(conn).get_table_names())
    finally:
        engine.dispose()


def test_migrations_upgrade_downgrade_and_upgrade_again(fresh_database: URL) -> None:
    config = alembic_config(fresh_database)
    expected_tables = set(Base.metadata.tables)
    command.upgrade(config, "head")
    assert expected_tables <= table_names(fresh_database)
    # Use the newest irreversible revision ID instead of "base" once a
    # migration cannot be downgraded (e.g. PG-016 ALTER TYPE ... ADD VALUE).
    command.downgrade(config, "base")
    assert table_names(fresh_database) == {"alembic_version"}
    command.upgrade(config, "head")
    assert expected_tables <= table_names(fresh_database)
```

**When NOT to apply.** It proves the schema round-trips on an empty
database, not that data survives. Data migrations need their own tests
with rows in place. Irreversible migrations (dropping data, or
`ALTER TYPE … ADD VALUE` per PG-016) cannot downgrade to `base`: have
their `downgrade()` raise `NotImplementedError` and set the test's floor
revision to that migration ID (or step through reversible slices). Testing
one Postgres major, the pinned image, is enough for an application. A
library supporting several majors should run it as a version matrix in CI.
