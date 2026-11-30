---
type: Best-Practice Rule
title: Commit `uv.lock` for **both** apps and libraries
description: Commit `uv.lock` for **both** apps and libraries.
tags: [lockfile, reproducibility]
---

**What.** Check `uv.lock` into version control regardless of whether
the project is an app you deploy or a library you publish. The uv
docs are unambiguous: "it should be checked into version control,
allowing for consistent and reproducible installations across
machines."

**Why.** Two failure modes from skipping it:

1. **Non-reproducible CI / dev environments.** Without `uv.lock`, every fresh `uv sync` re-resolves against the current state of PyPI. The version you tested locally on Monday and the version CI installs on Wednesday can differ — possibly across a breaking change in a transitive. The bug shows up in CI for "no reason" and is impossible to bisect against the project's own history.
2. **Bisecting bugs becomes impossible.** When `git bisect` finds a regression, you want to install *that exact commit's dependencies* to confirm. No lockfile, no time travel.

The (out-of-date) advice that "libraries shouldn't commit lockfiles"
applies to *what gets published to PyPI* — the lockfile doesn't go
in the wheel and consumers resolve freely. But the *repo itself* is
where your CI, your tests, and your contributors live; they all need
the lockfile.

**How.**

```bash
# Typical workflow on first project setup
uv init --lib mylib
cd mylib
uv add httpx pydantic
uv add --dev pytest ruff mypy
# uv.lock is created automatically — commit it
git add pyproject.toml uv.lock
git commit -m "Initialize project"
```

Then ensure `uv.lock` is *not* in `.gitignore`:

```
# .gitignore — do NOT ignore uv.lock
.venv/
__pycache__/
*.pyc
.pytest_cache/
# uv.lock     <-- this line is wrong; remove it
```

**When NOT to apply.** Never. Even libraries should commit the
lockfile. The cost of having it is zero; the cost of not having it
is real reproducibility loss.
