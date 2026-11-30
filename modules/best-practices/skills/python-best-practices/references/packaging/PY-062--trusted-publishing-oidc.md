---
type: Best-Practice Rule
title: Publish via Trusted Publishing (OIDC) with PEP 740 attestations, not API tokens
description: "Publish from CI via **Trusted Publishing (OIDC)** with PEP 740 attestations (on by default in `pypa/gh-action-pypi-publish` v1.11.0+; never set `attestations: false`), not API tokens: isolate `uv build --no-sources` from the publish job (`id-token: write`, pinned actions/runner, `persist-credentials: false`, `enable-cache: false`)."
tags: [publishing, supply-chain, auth]
x-bp-when: publish
---

**What.** Configure PyPI Trusted Publishing for your GitHub Actions
workflow. Build in a dedicated job (`uv build --no-sources`, see
[UVP-026](../../../uv-best-practices/references/packaging/UVP-026--build-no-sources.md)) and pass
`dist/` to a separate publish job that uses
`pypa/gh-action-pypi-publish` (v1.11.0+, pinned by commit SHA) with
`id-token: write` permission — no API token needed. Keep PEP 740 build
provenance attestations enabled (the default on `gh-action-pypi-publish`
v1.11.0+): never set `attestations: false`. (For uv-native publishing via
`uv publish` + `astral-sh/attest-action`, see
[UVP-027](../../../uv-best-practices/references/packaging/UVP-027--oidc-trusted-publishing.md).)

The [PyPA guide](https://packaging.python.org/en/latest/guides/publishing-package-distribution-releases-using-github-actions-ci-cd-workflows/)
says building distributions in a publishing job is unsupported, and
publishing jobs should only download the built artifacts and upload
them.

```yaml
# .github/workflows/publish.yml
name: Publish to PyPI

on:
  release:
    types: [published]

permissions: {}

jobs:
  build:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@<sha>     # v5
        with:
          fetch-depth: 0                  # need full history for hatch-vcs / setuptools-scm
          persist-credentials: false
      - uses: astral-sh/setup-uv@<sha>    # v9.0.0
        with:
          version: "0.13.7"
          enable-cache: false
      - run: uv build --no-sources
      - uses: actions/upload-artifact@<sha>
        with: { name: dist, path: dist/ }

  publish:
    needs: build
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    environment: pypi              # require manual approval in repo settings
    permissions:
      id-token: write              # MANDATORY for OIDC trusted publishing & PEP 740 attestations
    steps:
      - uses: actions/download-artifact@<sha>
        with: { name: dist, path: dist/ }
      - name: Publish to PyPI
        uses: pypa/gh-action-pypi-publish@<sha>    # release/v1 (v1.11.0+)
        # No `with: password:` (OIDC handles auth) and no `attestations: false`
```

Register the trusted publisher at
`https://pypi.org/manage/account/publishing/`:

- Project name: `my-package`
- Owner: your GitHub org/user
- Repository: `my-package`
- Workflow filename: `publish.yml`
- Environment name: `pypi`

**Why.** Four real reasons:

1. **Long-lived API tokens are a persistent credential.** Stored as a `secrets.PYPI_API_TOKEN`, a token can be exfiltrated by a malicious dependency, a compromised CI step, or a leaked log. Once leaked, the attacker has unlimited time to publish malicious releases.
2. **OIDC tokens are ephemeral.** GitHub issues a short-lived (~15-minute) JWT signed by GitHub's keys, scoped to one workflow run. PyPI verifies the signature and the claim (this repo, this workflow, this environment). A leaked OIDC token expires before it can be reused.
3. **PEP 740 provenance attestations come free with Trusted Publishing.** `pypa/gh-action-pypi-publish` v1.11.0+ generates and uploads signed [PEP 740](https://peps.python.org/pep-0740/) attestations by default using the same `id-token: write` permission, tying each uploaded wheel/sdist to the exact repository, workflow file, commit SHA, and runner identity. Setting `attestations: false`, pinning an older action (<v1.11.0), or falling back to an API token drops this provenance chain.
4. **Trusted Publishing is PyPI's current recommendation.** API tokens still work but are documented as the legacy path.

The GitHub environment requirement (`environment: pypi`) adds a
manual-approval gate — combined with OIDC, even a compromised
workflow can't publish without the approval step. The guide requires
manual approval on the `pypi` environment and calls it typically
unnecessary on `testpypi`.

Once Trusted Publishing works, remove the old `PYPI_API_TOKEN` and
`TEST_PYPI_API_TOKEN` repository secrets and revoke those tokens in
your PyPI and TestPyPI account settings. A token left in place is
still a working credential.

**How.** End-to-end shape (with TestPyPI pre-flight per PY-064, pinned runner
per [REPO-016](../../../repo-best-practices/references/github-actions/REPO-016--pinned-runner-image.md),
and SHA-pinned actions per [REPO-019](../../../repo-best-practices/references/github-actions/REPO-019--action-commit-sha-pinning.md)):

```yaml
# .github/workflows/publish.yml
name: Publish

on:
  release:
    types: [published]

permissions: {}

jobs:
  build:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@<sha>
        with:
          fetch-depth: 0
          persist-credentials: false
      - uses: astral-sh/setup-uv@<sha>   # v9.0.0
        with:
          version: "0.13.7"
          enable-cache: false
      - run: uv build --no-sources
      - uses: actions/upload-artifact@<sha>
        with:
          name: dist
          path: dist/

  publish-testpypi:
    needs: build
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    environment:
      name: testpypi
      url: https://test.pypi.org/p/my-package
    permissions:
      id-token: write
    steps:
      - uses: actions/download-artifact@<sha>
        with: { name: dist, path: dist/ }
      - uses: pypa/gh-action-pypi-publish@<sha>   # release/v1 (v1.11.0+)
        with:
          repository-url: https://test.pypi.org/legacy/

  publish-pypi:
    needs: publish-testpypi
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    environment:
      name: pypi
      url: https://pypi.org/p/my-package
    permissions:
      id-token: write
    steps:
      - uses: actions/download-artifact@<sha>
        with: { name: dist, path: dist/ }
      - uses: pypa/gh-action-pypi-publish@<sha>   # release/v1 (v1.11.0+)
        # No URL = defaults to PyPI; PEP 740 attestations uploaded automatically
```

Register both publishers at `https://pypi.org/manage/account/publishing/` and
`https://test.pypi.org/manage/account/publishing/` matching the environment
names. After publishing, verify the uploaded PEP 740 attestation:

```bash
uvx pypi-attestations verify pypi --repository https://github.com/OWNER/REPO \
  pypi:my_package-1.2.3-py3-none-any.whl
# Or inspect the "Provenance" section on https://pypi.org/project/my-package/<version>/
```

**When NOT to apply.** Two cases:

1. **Private indexes (Artifactory, internal Pulp).** Trusted Publishing and PEP 740 attestations via `gh-action-pypi-publish` work on PyPI and TestPyPI; private indexes typically require API tokens or basic auth (configure via `[[tool.uv.index]]` per [UVP-087](../../../uv-best-practices/references/packaging/UVP-087--non-pypi-publish-index.md)).
2. **Publishing from non-GitHub CI** without OIDC/Sigstore support. GitLab supports OIDC for PyPI; CircleCI does too. If your CI doesn't, fall back to short-lived project-scoped API tokens (rotated frequently, stored as a CI secret).
