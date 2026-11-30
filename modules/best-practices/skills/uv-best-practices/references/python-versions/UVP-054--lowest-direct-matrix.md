---
type: Best-Practice Rule
title: "Resolution strategy for libraries: matrix-test `lowest-direct` and `highest`"
description: "Resolution strategy for libraries: matrix-test `lowest-direct` and `highest`."
tags: [testing, dependencies, ci]
x-bp-when: publish
---

**What.** Libraries (published to PyPI) need to test against the
**floor** of their declared dependency ranges, not just the latest
versions. uv exposes `--resolution` to control which versions the
resolver picks; matrix the two ends in CI:

```bash
# lowest-direct: pin direct deps to their declared minimums; transitives latest-compatible
uv lock --resolution lowest-direct
uv sync --locked && uv run pytest

# highest (default): everything at latest compatible
uv lock --resolution highest
uv sync --locked && uv run pytest
```

`lowest-direct` catches "we said `>=2.4` but actually require a 2.5
feature." `highest` (the default) catches "an upper-bound on a dep
just expired and a new major broke us."

See the [uv resolution docs](https://docs.astral.sh/uv/concepts/resolution/#resolution-strategy).

**Why.** Two distinct classes of bug, both invisible without the matrix:

1. **Implicit floor violations.** A library declares `pandas>=2.0` because that's what the maintainer happened to have installed. Six months later someone reports "`pandas==2.0.3` users get `AttributeError`" — the code actually used a method added in 2.1. `lowest-direct` would have caught this at the first CI run.
2. **Upper-bound rot.** Users on the latest Python or latest dep version hit a regression nobody's environment caught because dev / CI was always on the "happy path" middle version. `highest` (default) pulls latest, surfacing the regression in the library's own CI before users see it.

`fork-strategy` is the companion control for wide `requires-python`
ranges:

- `fork-strategy = "fewest"` — produces the smallest lockfile, picking versions compatible with the *whole* `requires-python` range. Best for libraries that want a single coherent dependency set.
- `fork-strategy = "requires-python"` (default) — picks the latest compatible version *per Python version fork*. Best when newer Python versions can use newer deps that older Pythons can't.

**How.**

```yaml
# .github/workflows/test.yml
jobs:
  test:
    runs-on: ubuntu-24.04
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.12", "3.13", "3.14"]
        resolution: ["highest", "lowest-direct"]
    steps:
      - uses: actions/checkout@<40-char-commit-sha> # v5.0.0
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
          python-version: ${{ matrix.python-version }}
          enable-cache: true
      - name: Resolve at ${{ matrix.resolution }}
        run: uv lock --resolution ${{ matrix.resolution }}
      - run: uv sync --locked
      - run: uv run pytest
```

For libraries supporting a wide Python range, set `fork-strategy` in
`pyproject.toml`:

```toml
[tool.uv]
fork-strategy = "fewest"         # minimize lockfile bloat for >=3.9 ... <3.14
```

**When NOT to apply.** Applications (not libraries) — apps install
from the committed lockfile, so the floor doesn't matter; what
matters is "what does the lockfile resolve to right now." For apps,
test against the lockfile only. The matrix is library-specific.
