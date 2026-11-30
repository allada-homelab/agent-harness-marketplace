---
type: Best-Practice Rule
title: Broad `COPY . .` without a matching `.dockerignore`
description: Broad `COPY . .` is only safe when `.dockerignore` passes SEC-015; without comprehensive ignores, prefer narrow per-subtree copies.
tags: [secrets, image-size]
x-bp-when: dockerfile
---

**What.** Reject `COPY . .` / `COPY . /app` / `ADD . .` and similar
whole-context copies when the build context has no `.dockerignore` — or
has one that fails the SEC-015 comprehensiveness check.

**Why.** Whole-context copies are the single highest-blast-radius
instruction in Dockerfiles. With no `.dockerignore` (or a sparse one),
they slurp:

- `.git/` and its history (SEC-013)
- `.env*` files with secrets (SEC-012)
- `.venv/` / `node_modules/` with platform-mismatched binaries, IDE state, OS metadata, logs, and build artifacts (SEC-015)

The instruction itself isn't wrong — it's idiomatic and convenient — but
it's only safe when `.dockerignore` is actually doing its job. The two
rules form a pair: `COPY . .` *assumes* `.dockerignore` is comprehensive
(SEC-015). When that assumption silently breaks, every secret in the
working directory ships.

**How.** When you see `COPY . .` (or equivalent), check the same
build-context root for `.dockerignore`. If it's missing, fail SEC-001.
If it's present but incomplete, fail SEC-015. If it's comprehensive,
`COPY . .` is fine.

Lower-risk alternative when the project doesn't yet have a
comprehensive `.dockerignore` — copy specific subtrees instead:

```dockerfile
# narrow copies are safer because they don't depend on .dockerignore for safety
COPY pyproject.toml uv.lock /app/
COPY src/ /app/src/
COPY tests/ /app/tests/
```

This is verbose but explicit — every line names what enters the image.
The cost is maintenance (you remember to add new top-level dirs), the
benefit is that a missing `.dockerignore` can no longer leak secrets.

**When NOT to apply.** If `.dockerignore` is comprehensive (passes
SEC-015) and the project genuinely uses many top-level paths, `COPY . .`
is the right call. Don't force per-path copies just to feel safer — the
real safety boundary is `.dockerignore`, not the COPY syntax.
