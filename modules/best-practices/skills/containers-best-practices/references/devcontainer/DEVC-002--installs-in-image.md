---
type: Best-Practice Rule
title: Put long-running installs in the image, not `postCreateCommand`
description: Put long-running installs in the **image**, not `postCreateCommand`.
tags: [build-performance, dev-environment]
x-bp-when: devcontainer
---

**What.** Anything that takes more than a few seconds (`apt install`, language
toolchains, large CLI tools) belongs in the Dockerfile or as a `feature`,
not in `postCreateCommand` / `onCreateCommand`.

**Why.** Lifecycle commands run *every time the dev container is created*
(not just first-time setup). Heavy installs there:

- Make every "rebuild dev container" cycle take minutes.
- Are not cached by Docker — each rebuild repeats them from scratch.
- Defeat the whole point of a pre-built image.

A teammate cloning the repo waits 15 minutes the first time, then another
15 every time they rebuild — instead of pulling a ready image in seconds.

**How.**

```dockerfile
# in the dev container Dockerfile — cached, fast on rebuild
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev jq \
 && rm -rf /var/lib/apt/lists/*
```

```jsonc
// in devcontainer.json — only fast, repo-state-dependent things
"postCreateCommand": "uv sync"
```

Reserve `postCreateCommand` for:

- Installing project dependencies (`uv sync`, `npm ci`, `bundle install`) — fast and depends on the lockfile in the repo.
- Wiring up git hooks (`pre-commit install`).
- Generating a `.env` from a template if one doesn't exist.

**When NOT to apply.** When the install genuinely depends on per-clone state
(e.g. a private credential mounted at create time). Even then, prefer
caching aggressively.
