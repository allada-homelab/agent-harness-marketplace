---
type: Best-Practice Rule
title: Use the `secrets` property to declare recommended secret names
description: Use the top-level `secrets` property to declare *recommended* secret names (Codespaces offers an optional prompt; the devcontainer CLI ignores it); `--secrets-file` feeds lifecycle commands only.
tags: [secrets, configuration]
x-bp-when: devcontainer
---

**What.** The top-level `secrets` property ("Recommended secrets for this
dev container" in the spec schema) names the environment variables a
contributor should supply, with optional `description` and
`documentationUrl`. It stores no values, it is a recommendation rather
than a requirement, and only some tools act on it:

| Tool | What it does with `secrets` |
|---|---|
| **GitHub Codespaces** | Lists the names on the "New with options" create page with an input box for any the user hasn't stored; entering a value is optional. Stored Codespaces secrets are injected as env vars. |
| **devcontainer CLI** | Ignores the property entirely — it never reads `secrets` and never fails for a missing one. |
| **Other consumers** | Informational: onboarding docs, editor tooltips. |

**Why.** It is the documented, discoverable place to say "this project
needs `OPENAI_API_KEY`", distinct from the plumbing (DEVC-008). Don't
rely on it for enforcement: no tool refuses to start the container when a
listed secret is missing, so a missing value still surfaces deep inside
the app unless your own script checks for it.

The CLI's separate secrets mechanism is `--secrets-file <json>`
(accepted by `devcontainer up` and `devcontainer run-user-commands`). It
injects the file's key/value pairs into the environment of **lifecycle
commands** (`onCreateCommand` … `postAttachCommand`) and the dotfiles
install, and masks the values in its log output. It does **not** set
them in `containerEnv`, so they are absent from `devcontainer exec`,
`docker exec` and the editor's terminals.

**How.**

```jsonc
{
  "image": "mcr.microsoft.com/devcontainers/python:3-3.14-trixie",
  "secrets": {
    "OPENAI_API_KEY": {
      "description": "OpenAI API key for the inference module",
      "documentationUrl": "https://platform.openai.com/api-keys"
    },
    "GITHUB_TOKEN": {
      "description": "GitHub PAT with repo + read:packages — needed for private deps"
    }
  },
  // local plumbing (DEVC-008): the value the running container sees
  "containerEnv": {
    "OPENAI_API_KEY": "${localEnv:OPENAI_API_KEY}"
  },
  // fail loudly yourself — no tool enforces the declaration
  "postCreateCommand": "test -n \"$OPENAI_API_KEY\" || { echo 'OPENAI_API_KEY is not set on the host' >&2; exit 1; }"
}
```

Secrets needed only during setup (e.g. a token for `uv sync` against a
private index) can come from a gitignored file via the CLI:

```bash
# .secrets.json (gitignored): { "GITHUB_TOKEN": "..." }
devcontainer up --workspace-folder . --secrets-file .secrets.json
```

Cite: [spec schema — secrets](https://github.com/devcontainers/spec/blob/main/schemas/devContainer.base.schema.json),
[GitHub — specifying recommended secrets](https://docs.github.com/en/codespaces/setting-up-your-project-for-codespaces/configuring-dev-containers/specifying-recommended-secrets-for-a-repository),
[CLI `--secrets-file` options (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/devContainersSpecCLI.ts#L172),
[lifecycle env injection](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-common/injectHeadless.ts#L518),
[log masking](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/devContainers.ts#L302-L307).

**Distinction from DEVC-008.**

| Mechanism | What it does | Reaches |
|---|---|---|
| `secrets` (top-level) | Declares recommended names + metadata. No values. | Codespaces create page; nothing locally |
| `containerEnv` + `${localEnv:...}` | Copies a host env var into the container at create time. | Every process in the container |
| `--secrets-file` (CLI) | Supplies values for setup only. | Lifecycle commands + dotfiles install |
| `mounts` of credential files | File-mounted secret material at a fixed path. | Anything that can read the path |

**When NOT to apply.**

- Single-developer projects where the secret-handling story is "I set the env var in my shell profile." `${localEnv:...}` alone is fine.
- For *non-secret* config (log levels, feature flags). Use `containerEnv` with literal values or `${localEnv:...}` — `secrets` is for things actually sensitive.
