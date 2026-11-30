---
type: Best-Practice Rule
title: Use named `[[tool.uv.index]]` entries, keep the `first-index` strategy, and keep credentials out of the URL
description: "Use named `[[tool.uv.index]]` entries, not the deprecated `index-url`/`extra-index-url`. Keep `first-index`. `default = true` drops PyPI. Credentials are never locked: use credential-free URLs and `UV_INDEX_<NAME>_*`, plus `authenticate = \"always\"` for indexes that forward to PyPI."
tags: [supply-chain, secrets, configuration]
x-bp-when: private-index
---

**What.** Configure additional package indexes — internal company
registries, PyTorch's CUDA wheel host, the TestPyPI staging
registry — via named `[[tool.uv.index]]` blocks in `pyproject.toml`,
**not** via the legacy `[tool.uv] index-url` / `extra-index-url`
settings (the settings schema marks both "(Deprecated: use `index`
instead.)"), the `--index-url` / `--extra-index-url` flags (uv 0.13.7
`--help` marks them deprecated in favour of `--default-index` /
`--index`), or `UV_INDEX_URL` / `UV_EXTRA_INDEX_URL`. Leave
`index-strategy` at its `first-index` default. Use `explicit = true`
on an index that should serve only the packages you route to it via
`[tool.uv.sources]` (e.g. a PyTorch wheel index). Keep the index URL
free of credentials and supply them per install context.

```toml
[[tool.uv.index]]
name = "internal"                # named: enables UV_INDEX_INTERNAL_* credentials
url = "https://pypi.corp.example/simple"
# first-index: a package found here is never taken from PyPI
```

See the [uv indexes docs](https://docs.astral.sh/uv/concepts/indexes/).

**Why.** Four real failure modes:

1. **Dependency confusion is what `first-index` prevents — keep it.** Under the default strategy, a package that exists on an index listed before PyPI (whether from `[[tool.uv.index]]`, `--index` or `--extra-index-url`) is "_always_ installed from that internal index, and never from PyPI" ([indexes docs](https://docs.astral.sh/uv/concepts/indexes/#searching-across-multiple-indexes)), which is the defence against the [`torchtriton` attack](https://pytorch.org/blog/compromised-nightly-dependency/) of December 2022. In uv 0.13.7, with an internal flat index serving `six` 0.0.1, `uv lock --upgrade` kept `six` 0.0.1 from the internal index although PyPI has 1.17.0. The residual risk is a package that is *missing* from the internal index: uv then falls through to PyPI, where anyone can register that name.
2. **`index-strategy = "unsafe-best-match"` brings dependency confusion back.** `unsafe-best-match` selects the best version from all indexes combined; the docs warn it "exposes users to the risk of 'dependency confusion' attacks". In the same project, `uv lock --upgrade --index-strategy unsafe-best-match` moved `six` from the internal 0.0.1 to PyPI's 1.17.0 — exactly what a squatter publishing a higher version on PyPI exploits. Never set it for private-index setups.
3. **`default = true` on any index removes PyPI as the fallback.** PyPI is only the default until another entry claims `default = true` (or `--default-index` is passed); `--index-url` is the legacy spelling of the same thing. In uv 0.13.7, a project whose only index was a `default = true` internal index failed `uv add idna` with "idna was not found in the package registry". Set it on a private index only when that index proxies everything you need.
4. **Credentials do not travel with the project.** "Credentials are _never_ stored in the `uv.lock` file", and `uv add` does not persist credentials attached to an index URL into `pyproject.toml` or `uv.lock` ([HTTP authentication docs](https://docs.astral.sh/uv/concepts/authentication/http/#persistence-of-credentials)), so every install context — CI, Docker, each developer — needs its own source: environment variables, netrc, keyring or `uv auth`. The environment-variable form only works for a *named* index and only when the variable name matches it: `UV_INDEX_<NAME>_USERNAME` / `_PASSWORD`, where `<NAME>` is the index `name` uppercased with non-alphanumeric characters replaced by `_` (`internal-proxy` → `UV_INDEX_INTERNAL_PROXY_PASSWORD`). Also: uv first tries a request without credentials, and an index that forwards unauthenticated requests to PyPI (e.g. GitLab) never fails it, so uv never sends credentials unless the index sets `authenticate = "always"` ([indexes docs](https://docs.astral.sh/uv/concepts/indexes/#using-credential-providers)).

The legacy `index-url` / `extra-index-url` forms follow the same priority rules (`--index-url` is an unnamed `default = true` entry, `--extra-index-url` an unnamed `--index`), but uv 0.13.7 prints no warning for them — a project with both in `[tool.uv]` locked silently — so a reviewer has to catch them. Being unnamed, they also cannot be targeted by `[tool.uv.sources]` or `UV_INDEX_<NAME>_*` credentials.

**How.**

```toml
# pyproject.toml — multiple indexes, safe by default

[[tool.uv.index]]
name = "pypi"
url = "https://pypi.org/simple"
default = true                   # fallback for everything not pinned

[[tool.uv.index]]
name = "internal"
url = "https://pypi.corp.example/simple"   # no credentials in the URL
# authenticate = "always"                  # only if the index forwards anonymous requests to PyPI

[[tool.uv.index]]
name = "pytorch-cu121"
url = "https://download.pytorch.org/whl/cu121"
explicit = true                  # serves only packages routed here below

[tool.uv.sources]
torch = { index = "pytorch-cu121" }

# Strategy: keep the safe default. Do NOT set:
# [tool.uv]
# index-strategy = "unsafe-best-match"   # disables dep-confusion protection
```

Migrate legacy settings: `[tool.uv] index-url = "…"` becomes a named
`[[tool.uv.index]]` entry with `default = true`; each `extra-index-url`
becomes a named `[[tool.uv.index]]` entry; on the CLI use
`--default-index` / `--index`.

Authentication for private indexes goes through environment variables
derived from the index name (`internal` → `INTERNAL`; `internal-proxy`
→ `INTERNAL_PROXY`):

```bash
export UV_INDEX_INTERNAL_USERNAME="${INTERNAL_USER}"
export UV_INDEX_INTERNAL_PASSWORD="${INTERNAL_TOKEN}"
```

In CI, set those via the runner's secret store; never commit credentials.
For keyring-based providers, see UVP-085.
On a developer machine, `uv auth login` (uv 0.8.15+) stores them once
instead; read the secret from stdin so it stays out of shell history:

```bash
uv auth login pypi.corp.example --username alice --password -   # prompts on stdin
```

The store is a plaintext file (`~/.local/share/uv/credentials/credentials.toml`
on Unix); the encrypted system keychain backend is the `native-auth`
preview feature. Source: https://docs.astral.sh/uv/concepts/authentication/cli/

**When NOT to apply.** Single-index projects that only use public
PyPI — no `[[tool.uv.index]]` block needed; PyPI is the default.
This rule kicks in once you have a *second* index.
