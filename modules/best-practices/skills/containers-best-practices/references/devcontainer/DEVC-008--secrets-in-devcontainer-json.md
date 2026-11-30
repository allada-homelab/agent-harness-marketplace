---
type: Best-Practice Rule
title: Don't commit secrets in `devcontainer.json`
description: Don't commit secrets in `devcontainer.json`; use `${localEnv:...}` or a mounted env file. `containerEnv`/`remoteEnv` are not secret handling (`docker inspect` shows `containerEnv`), so setup-only credentials go through `--secrets-file` / Codespaces secrets.
tags: [secrets, configuration]
x-bp-when: devcontainer
---

**What.** `devcontainer.json` is checked into the repo. Anything inside it
— including `containerEnv` values, `args`, `mounts` — is visible to anyone
with read access. Secrets must be sourced from outside the file.

**Why.** Real failure mode: `containerEnv.API_KEY = "sk-..."` committed to
GitHub. Public/private doesn't matter — collaborators, CI logs, and search
indexers all see it. GitHub's secret scanner will flag it, but only after
it's already on someone's screen.

**How.** Use `${localEnv:VAR_NAME}` to pull from the host environment at
container-create time:

```jsonc
{
  "containerEnv": {
    "GITHUB_TOKEN": "${localEnv:GITHUB_TOKEN}",
    "OPENAI_API_KEY": "${localEnv:OPENAI_API_KEY}"
  }
}
```

Or mount a host file:

```jsonc
"mounts": [
  "source=${localEnv:HOME}/.config/myapp/credentials,target=/home/vscode/.config/myapp/credentials,type=bind,readonly"
]
```

Document required host env vars in the repo README so contributors know what
to set before opening the dev container.

**`containerEnv` and `remoteEnv` keep the value out of the file, not out
of sight.** Neither is handled as a secret: the spec says the reference
implementation does "not (and need not) treat `remoteEnv` as secrets".
A `containerEnv` value is set on the container, so `docker inspect`
(`Config.Env`) and a plain `docker exec … env` show it to anyone with
Docker access (checked: a `-e` variable appeared verbatim in
`docker inspect`). So:

- Credentials the **running** app needs: `${localEnv:...}` into
  `containerEnv` as above, as an accepted exposure.
- Credentials needed only for **setup** (e.g. a private-index token for
  `uv sync`): use the tool's secrets mechanism — the CLI's
  `--secrets-file` or Codespaces secrets (DEVC-020) — so the value reaches
  lifecycle commands without being stored on the container.

Cite: [spec — secrets support (remoteEnv is not a secret)](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/secrets-support.md?plain=1#L21-L32).

**When NOT to apply.** Never — secrets always belong outside the file.
