---
type: Best-Practice Rule
title: Let `setup-uv` handle caching; never cache `.venv` across runs
description: "Let `setup-uv` handle caching (`prune-cache: false` default since v9; enable pruning only when hitting cache-size caps or on manual/GitLab caches), and never cache `.venv` across runs."
tags: [caching, ci]
x-bp-when: ci
---

**What.** Use the `setup-uv` action's built-in caching:

```yaml
- uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
  with:
    version: "0.13.7"
    enable-cache: true                # default is "auto"; explicit is clearer
```

The action caches `~/.cache/uv` (the wheel/source-dist cache), keyed
on hashed `**/uv.lock`, `**/pyproject.toml`, and `**/requirements*.txt`
contents. Since `setup-uv` v9.0.0, `prune-cache` defaults to **`false`**
(it was `true` through v8.x) because preserving pre-built wheels is
usually faster on GitHub Actions than re-downloading them; turn
`prune-cache: true` back on only when your repository hits GitHub
Actions cache-size caps (10 GB) or when persisting manual/GitLab caches
where `uv cache prune --ci` keeps cache bloat down.

Do **not** add `actions/cache` on top of this for the uv directory —
duplicated work. And **never** cache `.venv/` across runs.

**Why.**

1. **`.venv/` is architecture-specific.** A venv built on one runner image (e.g. `ubuntu-24.04` / glibc N) restored to a different runner image (or a self-hosted runner with a different libc) has compiled wheels that segfault or fail to import at runtime. The cache hit produces a "working" environment that crashes on use.
2. **The lockfile drives reproducibility, not the venv.** If the cache is the uv wheel cache + the lockfile, then `uv sync --locked` recreates the venv deterministically. Caching the venv itself adds nothing the lockfile + cache don't already provide, and adds the segfault risk above.
3. **`setup-uv` knows the right cache key.** Hand-rolled `actions/cache` setups commonly key on `pyproject.toml` (changes too rarely) or `requirements.txt` (which you shouldn't have — see UVP-014). The action keys on `uv.lock`, which is what actually drives resolution.

**How.**

```yaml
# minimal correct shape (setup-uv v9 keeps prune-cache: false by default)
- uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
  with:
    version: "0.13.7"
    enable-cache: true
    # prune-cache: true              # opt in only if hitting GitHub Actions cache-size caps
    python-version: "3.12"
- run: uv sync --locked
- run: uv run pytest

# matrix across Python versions — cache stays per-version automatically
strategy:
  matrix:
    python-version: ["3.11", "3.12", "3.13"]
steps:
  - uses: actions/checkout@<40-char-commit-sha> # v5.0.0
  - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
    with:
      version: "0.13.7"
      python-version: ${{ matrix.python-version }}
      enable-cache: true
  - run: uv sync --locked
  - run: uv run pytest
```

If you must use `actions/cache` manually (non-GitHub CI, or for an
expert reason), use this key shape and prune if cache size matters:

```yaml
- uses: actions/cache@<40-char-commit-sha> # v4.2.0
  with:
    path: /tmp/.uv-cache            # with UV_CACHE_DIR=/tmp/.uv-cache on the job
    key: uv-${{ runner.os }}-${{ matrix.python-version }}-${{ hashFiles('uv.lock') }}
    restore-keys: |
      uv-${{ runner.os }}-${{ matrix.python-version }}-
# ... sync, run tests ...
- run: uv cache prune --ci          # optional: keep only source-built wheels if cache size is tight
```

`runner.os` matters because wheel ABIs differ by OS. `matrix.python-version`
matters because Python ABI changes between minor versions.

When cache size is constrained (GitHub Actions 10 GB repo quota, GitLab
shared runners in UVP-033, or manual caches), set `prune-cache: true`
on `setup-uv` or run `uv cache prune --ci` at the end of the job. It
removes pre-built wheels and unzipped source distributions while keeping
source-built wheels that are expensive to rebuild
([uv cache docs](https://docs.astral.sh/uv/concepts/cache/#caching-in-continuous-integration)).

**When NOT to apply.** Self-hosted runners with no network access —
caching is moot because there's nothing to cache against. In that
case, populate a local PyPI mirror via `[[tool.uv.index]]` and disable
downloads (UVP-052).
