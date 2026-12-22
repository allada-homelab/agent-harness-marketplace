---
type: Best-Practice Rule
title: Use SQLAlchemy 2.0 `DeclarativeBase`, `Mapped[T]` / `mapped_column()`, and 2.0 `select()`; never legacy `session.query()`
description: Use SQLAlchemy 2.0 `DeclarativeBase`, `Mapped[T]` / `mapped_column()`, and 2.0 `select()`; never legacy `session.query()` or `declarative_base()`.
tags: [typing, deprecation, sql]
x-bp-when: sqlalchemy
generated: {by: "agent:claude-code", at: "2026-12-21T13:29:58.032844Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T13:29:13.041170Z", x-bp-against: "SQLAlchemy 2.0 docs (2026-12-21)"}
  - {by: "agent:claude-code", at: "2026-12-21T13:29:58.032844Z", x-bp-against: "SQLAlchemy 2.0 and PostgreSQL 18 docs (2026-12-21)"}
---

**What.** Define ORM models by subclassing `sqlalchemy.orm.DeclarativeBase`
with typed `Mapped[T]` annotations and `mapped_column()`, and write all
queries using SQLAlchemy 2.0's `select()` / `insert()` / `update()` /
`delete()` executed via `session.execute()` / `session.scalars()` /
`session.scalar()`. Do not use legacy 1.x `declarative_base()`, untyped
`Column()`, or `session.query()`.

**Why.** `session.query()` is legacy 1.x API and is **not supported at all**
on `AsyncSession` (`AttributeError: 'AsyncSession' object has no attribute
'query'`). Legacy `Column(String)` requires mypy plugins and leaves
pyright/basedpyright guessing attribute types; `Mapped[str]` +
`mapped_column()` is natively understood by every standard Python type
checker with zero plugins, derives nullability directly from `T | None`,
and keeps sync and async query code identical.

Source: <https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html>

> The mapped_column() construct in modern Python is normally augmented by the use of PEP 484 Python type annotations, where it is capable of deriving its column-configuration information from type annotations associated with the attribute as declared in the Declarative mapped class.
> — SQLAlchemy 2.0 docs

Source: <https://docs.sqlalchemy.org/en/20/changelog/whatsnew_20.html>

> The prominence of Python typing is significant not only so that type checkers like mypy can run without plugins; more significantly it allows IDEs like vscode and pycharm to take a much more active role in assisting with the composition of a SQLAlchemy application.
> — SQLAlchemy 2.0 docs, What's New

**How.**

```python
from sqlalchemy import String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass  # attach naming_convention MetaData per PG-017


class User(Base):
    __tablename__ = "user"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)  # NOT NULL inferred
    bio: Mapped[str | None] = mapped_column(default=None)  # NULLABLE inferred


async def find_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email))
```

Pair with `naming_convention` ([PG-017](../postgres-migrations/PG-017--metadata-naming-convention.md))
and `expire_on_commit=False` + `lazy="raise"` (PG-018).

**When NOT to apply.** Legacy SQLAlchemy 1.4 codebases mid-migration can
convert model-by-model (2.0 `select()` already works in 1.4 with
`future=True`); new code has no reason to introduce `session.query()` or
untyped `Column()`.
