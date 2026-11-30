---
type: Best-Practice Rule
title: Required `[project]` metadata for publishing
description: "Required `[project]` metadata for publishing: `description`, `readme`, `requires-python`, `license` (SPDX) + `license-files`, `classifiers`, `urls`."
tags: [packaging, publishing]
x-bp-when: publish
---

**What.** Beyond the mandatory `name` and `version`, every package
published to PyPI should declare:

- `description` — one-line summary (shows in PyPI search results and on the PyPI landing page)
- `readme` — pointer to `README.md` with content-type
- `requires-python` — a floor like `">=3.11"` (PY-003 cross-references UVP-003)
- `license` — SPDX string per PEP 639 (PY-060)
- `classifiers` — Trove classifiers for discoverability
- `urls` — Homepage, Documentation, Repository, Changelog, Issues
- `authors` — name + email

**Why.** Missing fields cause silent quality loss:

1. **Missing `requires-python`** — `pip install` succeeds on incompatible Python versions, then crashes at import time with `SyntaxError` or `ImportError`. Users blame your package; the actual issue is they're on Python 3.9 and you use `match/case`.
2. **Missing `classifiers`** — PyPI search ranks by classifiers and filters by them ("show me only Python 3.12-compatible packages"). Without classifiers, you're invisible to filtered searches.
3. **Missing `urls`** — PyPI's "Project links" sidebar is blank. Users can't find your repo, issue tracker, or changelog. Looks abandoned.
4. **Missing `readme`** — PyPI shows "no description provided." Most adoption decisions happen on the PyPI landing page.

**How.**

```toml
[project]
name = "my-package"
version = "1.0.0"
description = "One-line summary, ~80 chars, used as PyPI headline."
readme = "README.md"
requires-python = ">=3.11"
license = "Apache-2.0"
license-files = ["LICENSE"]
authors = [
  {name = "Alice Smith", email = "alice@example.com"},
]
maintainers = [
  {name = "Bob Jones", email = "bob@example.com"},
]
keywords = ["http", "async", "api-client"]
classifiers = [
  "Development Status :: 5 - Production/Stable",
  "Programming Language :: Python :: 3",
  "Programming Language :: Python :: 3.11",
  "Programming Language :: Python :: 3.12",
  "Programming Language :: Python :: 3.13",
  "Programming Language :: Python :: 3.14",
  "Programming Language :: Python :: 3.15",
  "Topic :: Software Development :: Libraries :: Python Modules",
  "Operating System :: OS Independent",
]

[project.urls]
Homepage = "https://my-package.example.com"
Repository = "https://github.com/alice/my-package"
Documentation = "https://my-package.readthedocs.io"
Changelog = "https://github.com/alice/my-package/blob/main/CHANGELOG.md"
Issues = "https://github.com/alice/my-package/issues"
```

Run `twine check dist/*` after building to catch most metadata
problems before upload.

**When NOT to apply.** Internal packages on private indexes can skimp
on classifiers and PyPI-shaped metadata; private index UIs typically
don't surface them. Public PyPI packages need all of the above.
