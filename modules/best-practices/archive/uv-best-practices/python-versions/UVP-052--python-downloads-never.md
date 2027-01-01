---
type: Best-Practice Rule
title: "`UV_PYTHON_DOWNLOADS=never` in network-restricted CI"
description: "`UV_PYTHON_DOWNLOADS=never` in air-gapped CI; `manual` when an explicit `uv python install` step provisions Python."
tags: [network, ci]
x-bp-when: ci
---

**What.** In CI environments without (or with restricted) network
access to download Python builds, set:

```bash
export UV_PYTHON_DOWNLOADS=never
```

or in `pyproject.toml` / `uv.toml`:

```toml
[tool.uv]
python-downloads = "never"
```

**Why.** By default, uv will *automatically download* a managed
Python build from the
[python-build-standalone](https://github.com/astral-sh/python-build-standalone)
project if the required version isn't found locally. In environments
where this network call fails — locked-down CI, air-gapped systems,
corporate proxies that intercept HTTPS — the failure mode is a
confusing network error rather than a clean "Python not found":

```
error: Failed to download cpython-3.12.7-linux-x86_64-gnu.tar.gz
  Caused by: error sending request for url
  Caused by: error trying to connect: tcp connect error: Connection refused
```

The actual problem ("we don't have Python 3.12 installed and we
can't download it") is buried under network noise. Worse, the build
can hang on retries.

With `UV_PYTHON_DOWNLOADS=never`, the same situation fails at once
(uv 0.13.7, `uv sync` with `3.9.1` in `.python-version`; the "in …"
list of places searched varies with the command):

```
error: No interpreter found for Python 3.9.1 in managed installations

hint: A managed Python download is available for Python 3.9.1, but Python downloads are set to 'never'
```

— which is clear, actionable, and points at the actual fix
(provision Python via the system or `setup-uv`'s `python-version`
input, instead of expecting uv to fetch it).

**How.**

```yaml
# GitHub Actions in a restricted environment
env:
  UV_PYTHON_DOWNLOADS: "never"
jobs:
  test:
    runs-on: self-hosted-restricted
    steps:
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
          python-version: "3.12"        # setup-uv handles Python provisioning
      - run: uv sync --locked
      - run: uv run pytest
```

For disabling Python downloads inside Dockerfile builds that use the
base image's system Python, see
[UV-007](../../../containers-best-practices/references/uv-python/UV-007--uv-python-downloads.md)
in `containers-best-practices`.

Pair with `[[tool.uv.index]]` if your CI also can't reach PyPI:

```toml
[tool.uv]
python-downloads = "never"

[[tool.uv.index]]
name = "internal"
url = "https://pypi.corp.example/simple"
default = true
```

The default is `automatic`. For a pipeline that provisions Python in
an explicit `uv python install` step, the middle setting `manual`
(`UV_PYTHON_DOWNLOADS=manual`) is a better fit: it allows "Python
downloads during `uv python install`" only
([docs](https://docs.astral.sh/uv/concepts/python-versions/#disabling-automatic-python-downloads)),
so an implicit download during `uv sync` or `uv run` fails with a hint
that names the install command:

```
hint: A managed Python download is available for Python 3.9.1, but Python downloads are set to 'manual', use `uv python install 3.9.1` to install the required version
```

Keep `never` for air-gapped builds, where even the explicit step
cannot reach the download host.

**When NOT to apply.** Standard GitHub-hosted runners with unrestricted
network access — let uv (or `setup-uv`) auto-provision Python. The
rule applies to *restricted* CI environments specifically.
