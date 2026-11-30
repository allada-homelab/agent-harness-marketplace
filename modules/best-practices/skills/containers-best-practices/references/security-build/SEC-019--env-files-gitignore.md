---
type: Best-Practice Rule
title: "`.env` files must be in `.gitignore`, not just `.dockerignore`"
description: "`.env` files must be in `.gitignore` (not only `.dockerignore`) *and* must not already be git-tracked — `git rm --cached` is required to actually untrack a previously-committed `.env`."
tags: [secrets]
---

**What.** SEC-001 / SEC-015 cover excluding `.env*` from the *Docker
build context*. This rule checks the *git working tree* (canonical repo-level
rule: [REPO-024](../../../repo-best-practices/references/hooks-and-bots/REPO-024--env-files-gitignore.md)):
any `.env`, `.env.local`, `.env.production`, etc. present in the repo root must
be listed in `.gitignore`, and must not already be tracked by git.

Specifically, flag:

1. `.env` exists in repo and **isn't** in `.gitignore`.
2. `.env` is in `.gitignore` but is **already tracked** (was committed before the ignore was added — `git rm --cached` is required to actually untrack it).
3. `.env*` patterns are in `.gitignore` but `.env.example` (or `.env.template`) is *also* ignored, so the template can't be committed.

**Why.** `.dockerignore` only protects the image. If `.env` is committed
to git, the secret is already in the repository history — every clone
of the repo (CI, contributors, fork) has the credential, and rotating
the secret without rewriting git history doesn't undo the exposure.
This is the most common secret-leak vector in practice and has nothing
to do with containers, but the `containers` plugin notices the symptom
(`.env` files near a Dockerfile) and can flag it.

The "tracked file in `.gitignore`" case is uniquely deceptive: the
file *looks* ignored (`git status` doesn't list it), but `git ls-files
.env` shows it's tracked — every commit still picks up changes.

**How.** Checks to run:

```bash
# 1. .env exists but not in .gitignore?
if [ -f .env ]; then
  git check-ignore .env >/dev/null 2>&1 || echo "FAIL: .env not gitignored"
fi

# 2. .env in .gitignore but already tracked?
if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  echo "FAIL: .env is tracked by git; run 'git rm --cached .env'"
fi

# 3. .env.example accidentally ignored?
if [ -f .env.example ] && git check-ignore .env.example >/dev/null 2>&1; then
  echo "FAIL: .env.example is gitignored — won't be committed as a template"
fi
```

A correct `.gitignore` shape:

```
# Real secrets — gitignored
.env
.env.local
.env.*.local
.env.development
.env.production

# Template — explicitly committed (not ignored)
!.env.example
```

If `.env` is already tracked, remediation is two steps — and rotating
the secrets it contained is mandatory because the value is in git
history:

```bash
git rm --cached .env       # untrack without deleting the local copy
echo ".env" >> .gitignore
git add .gitignore
git commit -m "Stop tracking .env"
# Then: rotate every secret that was ever in the file. The values are still
# in git history and remain valid until rotated.
```

**When NOT to apply.** Single-developer prototypes with no real
credentials and no plans to share the repo — the rule still applies in
principle but the consequences are small. Don't disable the check; just
weigh the urgency.
