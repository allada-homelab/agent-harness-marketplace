---
type: Best-Practice Rule
title: Derive version from git tags; declare `dynamic = ["version"]`
description: Derive version from git tags via `hatch-vcs` (hatchling>=1.27) or `setuptools-scm` (setuptools>=77.0.3) and list it in `dynamic = ["version"]`; read other distributions' versions with `importlib.metadata.version()`.
tags: [versioning, packaging]
x-bp-when: packaged
---

**What.** Don't hand-maintain a version string in both
`pyproject.toml` and `__init__.py` (they will drift). The preferred
setup is a build backend plugin that derives the version from git
tags at build time. Whatever computes the version, list it in
`dynamic`: the [spec](https://packaging.python.org/en/latest/specifications/pyproject-toml/#pyproject-toml-dynamic)
says a backend CANNOT fill in a key that `dynamic` does not list.

```toml
[build-system]
requires = ["hatchling>=1.27", "hatch-vcs"]
build-backend = "hatchling.build"

[project]
name = "my-package"
dynamic = ["version"]      # version comes from VCS

[tool.hatch.version]
source = "vcs"
```

For setuptools-based projects, use `setuptools-scm`:

```toml
[build-system]
requires = ["setuptools>=77.0.3", "setuptools-scm>=8"]
build-backend = "setuptools.build_meta"

[project]
name = "my-package"
dynamic = ["version"]

[tool.setuptools_scm]
write_to = "src/mypackage/_version.py"
```

**Why.** Two failure modes from hand-maintained versions:

1. **Drift between sources.** A release cut with `version = "1.2.3"` in `pyproject.toml` and `__version__ = "1.2.4"` in `__init__.py` produces an inconsistent package — `pip show` says one number, `python -c "import mypackage; print(mypackage.__version__)"` says another. Users hit confusing version-mismatch bugs.
2. **Forgotten bump.** Cut a release, push tag `v1.2.3`, forget to update `pyproject.toml`. The release is built as version `1.2.2` (whatever was last in pyproject), confuses your registry, and you can't re-release v1.2.3 because the version is reserved.

VCS-derived versions eliminate both: the tag is the version. Bump
the tag, build, publish. The `__version__` attribute (if needed at
runtime) reads from package metadata:

```python
# src/mypackage/__init__.py
from importlib.metadata import version
__version__ = version("my-package")   # pass the distribution name from [project] name
```

When a project keeps a version in source *and* in metadata (a
`__version__` the backend reads, or one written to `_version.py`),
the [packaging guide](https://packaging.python.org/en/latest/discussions/single-source-version/)
recommends a test that the two agree:

```python
import importlib.metadata
import mypackage

def test_version_matches_metadata():
    assert mypackage.__version__ == importlib.metadata.version("my-package")
```

To read *another* distribution's version, call
`importlib.metadata.version("dist-name")`. Import packages are not
required to define `__version__` ([versioning
discussion](https://packaging.python.org/en/latest/discussions/versioning/)),
so read a third-party `__version__` only from a package known to
provide it.

**How.** hatch-vcs setup:

```toml
[build-system]
requires = ["hatchling>=1.27", "hatch-vcs"]
build-backend = "hatchling.build"

[project]
name = "my-package"
dynamic = ["version"]

[tool.hatch.version]
source = "vcs"
# Optional: customize the version format
# fallback-version = "0.0.0.dev"

[tool.hatch.build.hooks.vcs]
# Optional: write a version file at build time
version-file = "src/mypackage/_version.py"
```

setuptools-scm setup:

```toml
[build-system]
requires = ["setuptools>=77.0.3", "setuptools-scm>=8"]
build-backend = "setuptools.build_meta"

[tool.setuptools_scm]
# Writes the version on build so package can read it at runtime
write_to = "src/mypackage/_version.py"
version_scheme = "post-release"        # or "guess-next-dev", etc.
local_scheme = "no-local-version"      # important for PyPI publishing
```

In CI release workflows, check out with `fetch-depth: 0` so tags are present
when `hatch-vcs` or `setuptools-scm` computes the version (PY-062,
[UVP-027](../../../uv-best-practices/references/packaging/UVP-027--oidc-trusted-publishing.md)).

Tag and release:

```bash
# Update CHANGELOG, commit
git tag v1.2.3
git push --tags

# Build — version is "1.2.3" from the tag
uv build

# Publish (PY-062 — trusted publishing in CI)
```

**When NOT to apply.** Two real cases:

1. **No git repo.** Internal tooling distributed without VCS — hardcode in `pyproject.toml` only (not `__init__.py`), or let the backend read `__version__` with `dynamic = ["version"]` plus the agreement test above.
2. **Calendar versioning.** If you release on a schedule (`2026.05.01`) and want explicit control, hardcoded versions in pyproject.toml are simpler. Even then, don't duplicate the string in `__init__.py`.
