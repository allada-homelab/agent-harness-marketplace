---
type: Best-Practice Rule
title: No secrets in instruction files
description: No secrets, credentials or tokens in any instruction file.
tags: [secrets]
---

**What.** No secret, credential, token, or connection string appears in
any instruction file. Reference an environment variable or secret store
by name instead, and back the repository with secret scanning
([REPO-004](../../../repo-best-practices/references/hooks-and-bots/REPO-004--repo-secret-scanning.md))
and pre-commit/CI hygiene
([REPO-012](../../../repo-best-practices/references/hooks-and-bots/REPO-012--push-protection-secret-scanning.md)).

**Why.** Instruction files are committed, shared, synced, and loaded into
model context and transcripts. A secret in one leaks everywhere those go.

**How.**

```markdown
The API token is in the `ACME_API_TOKEN` environment variable.
```

**When NOT to apply.** Never — instruction files are committed and copied into
model context and transcripts, so credentials must always live in environment
variables or a secret store.
