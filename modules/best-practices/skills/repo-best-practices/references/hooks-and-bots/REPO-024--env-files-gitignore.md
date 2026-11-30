---
type: Best-Practice Rule
title: Keep `.env*` and local secret files in `.gitignore` while committing `!.env.example`
description: Keep `.env*` and local secret files in `.gitignore`, verify none are tracked via `git ls-files`, and commit `!.env.example` with placeholders only.
tags: [secrets, environment-variables]
---

**What.** Ignore `.env`, `.env.*`, and local secret/key files in
`.gitignore`, explicitly re-include `!.env.example` (containing safe
placeholder values only), and verify with `git ls-files` that no real `.env`
file is already tracked in Git.

**Why.** Adding `.env` to `.gitignore` does **not** untrack a file that
was already committed, and ignoring `.env` only in `.dockerignore` still
exposes secrets to `git add .` and remote pushes. Committing `.env.example`
documents required environment variables for teammates and CI without
risking real credentials. For container builds, pair this with
[SEC-019](../../../containers-best-practices/references/security-build/SEC-019--env-files-gitignore.md)
in `containers-best-practices`.

**How.** In `.gitignore`:

```gitignore
# Local environment files and private keys — never commit real credentials.
.env
.env.*
!.env.example
*.pem
*.key
```

Verify nothing sensitive is already tracked in the index:

```bash
git ls-files '.env*' '*.pem' '*.key'
# Expected output: only `.env.example` (if present).
# If a real .env is tracked, untrack it AND rotate every credential inside it:
git rm --cached .env
```

**When NOT to apply.** Never commit real `.env` files containing live
secrets; if a repository stores encrypted secrets (e.g. SOPS/age), use an
explicit suffix like `.env.enc` or `secrets.sops.yaml` rather than
un-ignoring `.env`.
