---
type: Best-Practice Rule
title: Never embed credentials in git or direct-URL dependencies
description: Never embed credentials in git or direct-URL dependencies; use SSH, a credential helper, `.netrc` or `uv auth login`.
tags: [secrets, dependencies]
---

**What.** A git or direct-URL dependency in `pyproject.toml` carries
no user, password or token in its URL. Credentials come from outside
the project: SSH keys or a git credential helper for git, and a
`.netrc` file or the uv credentials store (`uv auth login`) for a
`package @ https://...` URL. Index credentials are covered by UVP-025.

**Why.** `pyproject.toml` and `uv.lock` are committed and shipped.
`uv add` strips credentials from a git URL unless you pass `--raw`
([uv docs — Git credentials](https://docs.astral.sh/uv/concepts/authentication/git/#persistence-of-credentials)),
but it *does* persist credentials in a direct URL, because there is no
other place to put them
([uv docs — HTTP credentials](https://docs.astral.sh/uv/concepts/authentication/http/#persistence-of-credentials)).
On uv 0.13.7, `uv add 'pkg @ https://<user>:<token>@host/pkg-1.0-py3-none-any.whl'`
writes `pkg = { url = "https://<user>:<token>@host/..." }` into
`[tool.uv.sources]` with the token in clear text, while the same
credentials on a `git+https://` URL are stripped. A hand-edited URL is never
stripped. The token then lives in git history, in every clone, and in
any sdist built from the project.

**How.** Write the URL without credentials and let uv find them:

```toml
[tool.uv.sources]
internal-lib = { git = "ssh://git@github.com/myorg/internal-lib", tag = "v1.2.3" }  # SSH key
vendor-pkg = { url = "https://files.example.com/vendor_pkg-1.0-py3-none-any.whl" }
```

```bash
uv auth login files.example.com   # or a ~/.netrc entry; uv reads both for direct URLs
```

A reviewer can check a project with one grep; every hit is a user or
token in an HTTP(S) URL and needs a look:

```bash
grep -nE 'https?://[^/@" ]+@' pyproject.toml uv.lock
```

**When NOT to apply.** Never. A credential in a committed file is
leaked; rotate it, even after you remove it. A bare SSH user
(`ssh://git@github.com/...`) is not a credential.
