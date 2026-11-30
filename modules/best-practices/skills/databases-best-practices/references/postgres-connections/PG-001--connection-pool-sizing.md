---
type: Best-Practice Rule
title: Size the per-process pool against max_connections; pre-ping and recycle pooled connections
description: Size the per-process pool against `max_connections` with `pool_pre_ping`, `pool_recycle`, and `pool_timeout`; disable prepared statements when using `NullPool` behind PgBouncer.
tags: [resource-limits, performance, timeouts]
x-bp-when: postgres
---

**What.** Create the async engine with `pool_size`, `max_overflow`, and
`pool_timeout` taken from settings (`5`, `5`, and `30` s by default), plus
`pool_pre_ping=True` and `pool_recycle=1800`. Keep credentials in
`SecretStr` (or construct the URL with `sqlalchemy.URL.create()`) rather
than plain `str`. Behind a transaction-mode pooler (PgBouncer), use
`NullPool` and disable driver-side prepared statements (PG-019).

**Why.** Each process can hold up to `pool_size + max_overflow`
connections, and Postgres refuses connections past `max_connections`
(typically 100). So `replicas × (pool_size + max_overflow)` has to stay
under it, with headroom for the migrate job and admin sessions, or a
scale-out starts failing with "too many clients". Making the knobs
settings means that sum is set per deployment instead of hard-coded.
`pool_timeout` bounds how long a request waits for a free slot before
failing fast instead of hanging indefinitely. `pool_pre_ping` tests each
connection at checkout and replaces one the server dropped (restart,
failover, killed idle TCP), so a request doesn't fail on a stale
connection. `pool_recycle` replaces a connection at checkout once it is
older than 30 minutes, which bounds how long any one connection lives.

Sources: <https://docs.sqlalchemy.org/en/20/core/pooling.html#disconnect-handling-pessimistic>,
<https://www.postgresql.org/docs/18/runtime-config-connection.html#GUC-MAX-CONNECTIONS>

> The approach adds a small bit of overhead to the connection checkout process, however is otherwise the most simple and reliable approach to completely eliminating database errors due to stale pooled connections.
> — SQLAlchemy 2.0.54 docs

> This parameter prevents the pool from using a particular connection that has passed a certain age
> — SQLAlchemy 2.0.54 docs

> Determines the maximum number of concurrent connections to the database server. The default is typically 100 connections
> — PostgreSQL 18.6 docs

**How.**

```python
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", frozen=True)

    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "app"
    db_user: str = "app"
    db_password: SecretStr
    # Per-process pool. Size against Postgres's max_connections across every replica:
    # replicas * (pool_size + max_overflow) must stay below it, with headroom for migrations/admin.
    pool_size: int = 5
    max_overflow: int = 5
    pool_timeout: float = 10.0

    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


# Called once per process (in the app's lifespan, FAPI-071), never per request.
def make_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url(),
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        pool_timeout=settings.pool_timeout,
        pool_pre_ping=True,  # replace a connection the server dropped before handing it out
        pool_recycle=1800,  # replace any connection older than 30 minutes
    )
```

Behind PgBouncer in transaction pooling mode, swap the pool for `NullPool`
and disable driver-side prepared statements (`prepare_threshold=None` for
`psycopg` v3, `statement_cache_size=0` for `asyncpg` — see PG-019).

**When NOT to apply.** Behind a transaction-mode pooler (PgBouncer), let
the pooler pool: use `NullPool` in the app (do not pass `pool_size`,
`max_overflow`, or `pool_timeout` alongside `NullPool`). `pool_recycle`
goes by connection *age* since it was opened, not by idle time, so it
doesn't protect against a middlebox with a shorter idle timeout;
`pool_pre_ping` catches that case. Pre-ping costs a round trip per
checkout, which is only worth measuring at very high checkout rates.
