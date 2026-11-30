---
type: Best-Practice Rule
title: Authenticate private GitHub git dependencies in CI with a PAT secret and `gh auth setup-git`
description: Authenticate private GitHub git dependencies in CI with a PAT repository secret plus `gh auth setup-git` after `gh auth login --with-token`.
tags: [auth, secrets, ci]
x-bp-when: ci
---

**What.** When `[tool.uv.sources]` (or a dependency URL) points at a
private GitHub repository, give CI a personal access token (PAT) with
read access to that repository. Store it as a repository secret. Log in
with `gh auth login --with-token`, then run `gh auth setup-git` to
register the git credential helper.

**Why.** uv fetches git dependencies through git, so git needs
credentials for `github.com`. An interactive `gh auth login` configures
the credential helper automatically, but `gh auth login --with-token`
does not. Without `gh auth setup-git`, the login step succeeds and the
uv fetch of the private repository then fails
([uv git authentication docs](https://docs.astral.sh/uv/concepts/authentication/git/#git-credential-helpers)).
A secret-based token also keeps the credential out of `pyproject.toml`
and `uv.lock`.

**How.** From the
[uv GitHub guide](https://docs.astral.sh/uv/guides/integration/github/#private-repos),
with a repository secret named `MY_PAT`:

```yaml
steps:
  - name: Register the personal access token
    run: echo "${{ secrets.MY_PAT }}" | gh auth login --with-token
  - name: Configure the Git credential helper
    run: gh auth setup-git
  - run: uv sync --locked
```

The `gh` CLI is installed on GitHub-hosted runners by default.

**When NOT to apply.** Projects with no private git dependencies.
Private packages served from an index use index credentials instead
(UVP-025).
