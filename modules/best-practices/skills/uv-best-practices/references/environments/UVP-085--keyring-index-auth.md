---
type: Best-Practice Rule
title: Keyring index auth needs `keyring-provider = "subprocess"` and a `keyring` on PATH, installed from public PyPI
description: Keyring index auth needs `keyring-provider = "subprocess"` and a `keyring` on PATH, installed with its plugin from public PyPI via `uv tool install`, never as a project dependency.
tags: [auth, secrets]
x-bp-when: private-index
---

**What.** To authenticate to a private index through a keyring plugin
(Google Artifact Registry, AWS CodeArtifact, Azure Artifacts), set
`keyring-provider = "subprocess"` (or `UV_KEYRING_PROVIDER=subprocess`),
put a `keyring` executable on `PATH`, and install `keyring` with its
plugin from public PyPI as a uv tool. Do not declare `keyring` or the
plugin as a project dependency.

**Why.** Keyring lookup is off by default (`disabled` is the default
provider), and `subprocess` is the only other mode: "The 'subprocess'
keyring provider invokes the `keyring` command to fetch credentials. uv
does not support additional keyring provider types at this time"
([HTTP authentication docs](https://docs.astral.sh/uv/concepts/authentication/http/#keyring-providers)).
A plugin installed without the setting is never consulted, and auth
fails. The plugin cannot come from the index it authenticates against:
"Because these two packages are required to authenticate to Artifact
Registry, they must be pre-installed from a source other than Artifact
Registry"
([Google guide](https://docs.astral.sh/uv/guides/integration/google/#authenticate-with-keyring-and-keyringsgoogle-artifactregistry-auth)).
As a project dependency it would be fetched by the very sync that needs
it, so a clean CI runner cannot bootstrap.

**How.**

```bash
# Pre-install keyring and the plugin from public PyPI
uv tool install keyring --with keyrings.google-artifactregistry-auth

export UV_KEYRING_PROVIDER=subprocess
export UV_INDEX_PRIVATE_REGISTRY_USERNAME=oauth2accesstoken   # username the plugin expects
```

`tool.uv.keyring-provider = "subprocess"` in `pyproject.toml` or
`uv.toml` does the same as the variable. The `keyring` CLI needs a
username in the URL; the vendor guides name it (`oauth2accesstoken` for
Artifact Registry, `aws` for CodeArtifact).

**When NOT to apply.** Indexes that accept a static token: pass it with
`UV_INDEX_<NAME>_PASSWORD` or `uv auth login` (UVP-025) and skip
keyring entirely.
