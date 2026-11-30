---
type: Best-Practice Rule
title: Don't substitute ARGs in `@sha256:` digests; use literal version+digest pairs
description: Image references with `@sha256:` digest must be fully literal; don't templatize the digest in Jinja/copier (template drift makes the version+digest pair inconsistent) and don't split version + digest across separate variables. A template's version choices are each a complete literal `image:tag@sha256` string kept current by Renovate.
tags: [pinning, reproducibility, supply-chain]
---

**What.** Image references with a digest pin — `image:TAG@sha256:HEX` —
should be **fully literal**. Don't write `python:${VERSION}-slim@sha256:${DIGEST}`
or templatize the digest line in Jinja/copier. Pin the literal pair and
bump both together (Renovate, Dependabot, or by hand) when you want to
update.

**Why.** Two well-documented failure modes — both real, both silent in
the wrong way:

1. **Template drift.** In a Jinja/copier template, `python:{{ version }}-slim@sha256:abc...` re-renders the `version` but leaves the digest fixed. After a `version` bump (say 3.12 → 3.13), the digest still points at the *3.12* manifest. The digest wins (it's content-addressed) so the build keeps pulling 3.12 — but is now *named* 3.13. Your "Python 3.13" CI is silently still 3.12. The bug doesn't show up until someone notices the version mismatch, which can take months.
2. **Skipped lockstep updates.** If the version and digest live on separate lines or in separate variables, it's easy to bump one without the other (manually, or with a `regexManager` configured for only one of them). Renovate / Dependabot can keep version + digest in lockstep — but **only when written as a literal pair on a single line** that the tool's matcher can capture as a unit.

There is also a third, weaker concern: **ARG expansion in `FROM`** has
historically had parser edge cases (see [moby/buildkit#579](https://github.com/moby/buildkit/issues/579)
and adjacent issues around quoted/multi-stage `FROM` references). The
exact behavior of "ARG inside `@sha256:`" varies across builder
versions and is not well-documented either way. Even if your current
builder handles it correctly, "don't do clever things in `FROM`" is a
defensible heuristic — but the *primary* arguments for the rule are
template drift and tooling lockstep, both of which apply regardless of
builder behavior.

**How.** Always write the full literal:

```dockerfile
FROM python:3.12-slim@sha256:740d94a19218c8dd584b92f804b1158f85b0d241e5215ea26ed2dcade2b9d138 AS base
```

Same rule for `COPY --from` references to non-final stages:

```dockerfile
COPY --from=ghcr.io/astral-sh/uv:0.12.17@sha256:10787c682e4184e4f290de1171fd4703dc63de99221f10fe1c99002ce7fa9acc /uv /uvx /bin/
```

For Renovate to keep these updated, configure a `regexManager` or use the
built-in `dockerfile` manager — both will bump version + digest as a pair.
A short comment makes the pair obvious to humans too:

```dockerfile
# Renovate: keep version + digest in lockstep
FROM python:3.12-slim@sha256:740d94a19218c8dd584b92f804b1158f85b0d241e5215ea26ed2dcade2b9d138 AS base
```

**Template recipe (Jinja/copier).** Keep the reference literal in the
template source so the template repo's own Renovate/Dependabot run bumps
it:

```dockerfile
# Dockerfile.jinja — no Jinja inside the image reference
FROM python:3.13-slim@sha256:<digest> AS base
```

If the version genuinely is a template question, make each choice a
**complete literal** `image:tag@sha256:...` string, and have a Renovate
[`customManagers`](https://docs.renovatebot.com/modules/manager/regex/)
regex (capturing `currentValue` and `currentDigest`) keep every choice
current:

```yaml
# copier.yml
python_image:
  type: str
  choices:
    "3.13": "python:3.13-slim@sha256:<digest-3.13>"
    "3.12": "python:3.12-slim@sha256:<digest-3.12>"
```

```dockerfile
FROM {{ python_image }} AS base
```

Never template the tag and the digest as separate variables
(`python:{{ ver }}-slim@sha256:{{ digest }}`) — nothing keeps them in
lockstep.

**When NOT to apply.** Throwaway local builds where you genuinely want
"newest matching tag" and don't care about reproducibility — drop the
digest entirely and rely on the tag alone. Don't mix the two.
