---
type: Best-Practice Rule
title: Use `migrate-to-uv` for poetry / pip-tools / PDM / Hatch — manually verify the resolver-output diff
description: Migrate with `osprey-oss/migrate-to-uv` (Poetry / PDM / Hatch / pip-tools) or, for pip, `uv add -r X.in -c X.txt` so old pins become constraints, then diff the resolved versions before committing.
tags: [dependencies, compatibility]
x-bp-when: requirements-files
---

**What.** For migrating an existing project to uv, use the community
[`migrate-to-uv`](https://github.com/osprey-oss/migrate-to-uv) tool
(maintained at `osprey-oss/migrate-to-uv`, not by Astral; PyPI
`migrate-to-uv`):

```bash
# one-shot migration
uvx migrate-to-uv

# or install locally
uv tool install migrate-to-uv
migrate-to-uv
```

It detects the existing tool (Poetry, pip-tools, PDM, Hatch, etc.)
from `pyproject.toml` and rewrites the relevant sections. **Then —
critically — diff the resolved lockfile vs. the old one** before
committing.

**Why.** uv's resolver and Poetry's resolver are **not equivalent**.
For the same `pyproject.toml`, they can pick different concrete
versions for transitive dependencies. Rippling published the
canonical write-up of this problem: they shipped different packages
to production mid-migration and only caught it via a custom
lockfile-diff tool (`cksync`). ([Rippling blog post](https://www.rippling.com/blog/rippling-migration-to-uv-from-poetry-python-dependency-management-at-scale))

Specific structural differences that cause drift:

1. **Caret version specifiers (`^5.1.3`)** are Poetry-only. `migrate-to-uv` converts them to PEP 508 ranges (`>=5.1.3,<6.0.0`), but the resulting range can resolve differently — Poetry's caret semantics include some pre-release behavior that uv's ranges don't.
2. **Dependency-group semantics differ.** Poetry's `[tool.poetry.group.<name>]` is similar to PEP 735 `[dependency-groups]` but not identical. Optional vs. dev vs. extras get conflated in conversion.
3. **`tool.poetry` vs PEP 621 `[project]`** — older Poetry projects put all metadata under `[tool.poetry]`. Migration moves it to `[project]`; hand-written specifications like `python = "^3.12"` need to become `requires-python = ">=3.12"` and easy to miss.

**How.**

```bash
# 1. Run the migration
uvx migrate-to-uv

# 2. Generate the new lockfile
uv lock

# 3. Verify resolver output — compare deps before and after
#    For a poetry project:
poetry export --without-hashes > /tmp/poetry-resolved.txt
uv export --no-hashes --no-dev > /tmp/uv-resolved.txt
diff <(sort /tmp/poetry-resolved.txt) <(sort /tmp/uv-resolved.txt)

# 4. For each differing package, decide:
#    - Is the new version safe? (read changelog)
#    - Should pyproject.toml constrain it more tightly?
#    - Or accept the drift and run the test suite to catch regressions

# 5. Run full test suite on the uv-resolved environment
uv sync --locked
uv run pytest

# 6. Stage and commit pyproject.toml + uv.lock + .python-version together
git add pyproject.toml uv.lock .python-version
git rm poetry.lock requirements.txt   # whatever the old tool used
git commit -m "Migrate to uv"
```

For complex projects, do the migration **on a branch** and run it
through staging before merging. The Rippling write-up describes
running the old and new environments in parallel for a period to
catch differences.

**Manual path for pip / pip-tools** (uv's own
[pip migration guide](https://docs.astral.sh/uv/guides/migration/pip-to-project/#importing-requirements-files);
uv's docs do not mention `migrate-to-uv`). Import the unpinned `.in`
files, and pass the old compiled `.txt` files as constraints with `-c`
so the versions do not move. Without `-c`, uv solves the `.in` file
again and picks new versions: the same drift as above.

```bash
uv init

# runtime deps; the old pins become constraints for the new uv.lock
uv add -r requirements.in -c requirements.txt

# dev deps: strip `-r requirements.in` include lines first,
# or the base deps also land in the dev group
sed '/^-r /d' requirements-dev.in | uv add --dev -r - -c requirements-dev.txt

# any other group
uv add -r requirements-docs.in -c requirements-docs.txt --group docs
```

Platform-specific compiled files (`requirements-win.txt` and so on)
have no markers, so they conflict as constraints. Add the markers
first with `uv pip compile requirements.in -o requirements-win.txt
--python-platform windows --no-strip-markers`, then pass each file
with its own `-c`. Diff the resolved versions as in step 3 before
committing.

**When NOT to apply.** Brand-new projects use `uv init` directly,
not the migration tool. The migration tool is for *existing*
projects with a non-uv lockfile/manifest.
