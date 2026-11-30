---
type: Best-Practice Rule
title: Publish from GitHub Actions via OIDC trusted publishing
description: "Publish to PyPI from GitHub Actions with OIDC trusted publishing: separate build and publish jobs, `id-token: write` only on publish, `enable-cache: false`, `persist-credentials: false`, `fetch-depth: 0` for VCS versioning, attestations from `astral-sh/attest-action`, and per-project tokens as the fallback."
tags: [publishing, supply-chain, auth]
x-bp-when: publish
---

**What.** When publishing to PyPI from GitHub Actions, use
[PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/) —
OIDC-based authentication that exchanges the GitHub Actions identity
token for a short-lived PyPI upload token. No `UV_PUBLISH_TOKEN`
secret, no API token rotation. `uv publish` checks for trusted
publishing by default in a supported environment (GitHub Actions,
GitLab CI/CD) and uses it.

Build and publish in **separate jobs**, so the build job never holds
`id-token: write`. Only the publish job gets that permission, and it
runs no project code.

See the [uv publish guide](https://docs.astral.sh/uv/guides/package/#publishing-your-package)
and the [GitHub Actions publishing guide](https://docs.astral.sh/uv/guides/integration/github/#publishing-to-pypi).

**Why.** Concrete benefits over long-lived API tokens:

1. **No secret to rotate or leak.** A PyPI API token committed by mistake (or exposed in a build log) is a publish-as-you incident until revoked. Trusted-publishing tokens are minted at job-run time and are short-lived; uv also attempts to invalidate the token after publishing, even if publishing fails. There's nothing in the repo or workflow secrets to steal.
2. **Bound to the workflow.** PyPI accepts the OIDC token only from the `<org>/<repo>`, workflow file and environment the project has configured as a trusted publisher. A fork can't publish to your project.
3. **Attestations can ride along.** `uv publish` does **not** generate [PEP 740 attestations](https://peps.python.org/pep-0740/). It uploads `*.publish.attestation` files it finds next to the distributions (since uv 0.9.12). Generate them in the publish job with `astral-sh/attest-action` before `uv publish`.

The setup on PyPI is one-time: on the project's "Publishing" tab,
add a trusted publisher naming the GitHub org, repo, workflow
filename and environment. The job's `environment` name must match
that entry.

**How.** Full workflow (follows the official example in the uv
GitHub Actions guide):

```yaml
# .github/workflows/release.yml
name: Publish release to PyPI

on:
  push:
    tags: ["v[0-9]+.[0-9]+.[0-9]+"]

jobs:
  build:
    runs-on: ubuntu-24.04
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@<40-char-commit-sha> # v5.0.0
        with:
          persist-credentials: false
          fetch-depth: 0             # required for VCS-derived dynamic versions (hatch-vcs / setuptools-scm)
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
          enable-cache: false        # no cache in a release job
      - run: uv build --no-sources   # UVP-026
      # Optional, but recommended: smoke-test both distributions
      - run: uv run --isolated --no-project --with dist/*.whl tests/smoke_test.py
      - run: uv run --isolated --no-project --with dist/*.tar.gz tests/smoke_test.py
      - uses: actions/upload-artifact@<40-char-commit-sha> # v4
        with:
          name: dist
          path: dist/

  publish:
    needs: build
    runs-on: ubuntu-24.04
    environment:
      name: pypi                     # must match the trusted publisher on PyPI
    permissions:
      id-token: write                # mint the OIDC token
    steps:
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
          enable-cache: false
      - uses: actions/download-artifact@<40-char-commit-sha> # v4
        with:
          name: dist
          path: dist/
      - name: Generate PEP 740 attestations
        uses: astral-sh/attest-action@<40-char-commit-sha> # v0.0.7
      - run: uv publish              # trusted publishing; uploads the attestations too
```

To make a missing trusted-publishing setup fail the job instead of
being skipped, set `--trusted-publishing always` (or
`trusted-publishing = "always"`). The default, `automatic`, tries
trusted publishing in a supported environment and continues without
it if that fails.

For registries that reject attestations (some third-party indexes),
opt out:

```bash
uv publish --no-attestations   # or UV_PUBLISH_NO_ATTESTATIONS=1
```

For GitLab CI/CD, uv supports trusted publishing too, but the PyPI
setup differs — see
[PyPI's trusted publisher docs](https://docs.pypi.org/trusted-publishers/using-a-publisher/).

**When NOT to apply.** Two cases:

1. **Publishing to a private registry that doesn't support OIDC.** Stay on `UV_PUBLISH_TOKEN` / `--token`, rotate regularly, store in the runner's secret manager (never in the repo). See UVP-087 for the index configuration.
2. **One-off manual publishes from a developer's laptop.** A laptop has no OIDC identity. Use a **per-project** PyPI API token, not an account-wide one, so the token cannot publish any other project. PyPI no longer accepts a username and password: pass the token with `--token` or `UV_PUBLISH_TOKEN` (the same as `--username __token__` with the token as password). uv does not revoke tokens passed explicitly, so revoke it yourself if it may have leaked. Prefer to make publishing CI-only.
