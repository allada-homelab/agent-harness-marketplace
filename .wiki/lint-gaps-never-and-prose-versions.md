---
type: decision
title: rules.py lints skip Never-only When NOT and prose-only version floors
description: rules.py lint does not flag a Never-only When NOT section or a prose version without x-bp-requires; CONVENTIONS allows the first and skips passing mentions of the second, so no lint is added.
tags: [best-practices, lint]
generated: {by: okf-wiki/unknown, at: 2026-12-21T12:06:18Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T12:06:18Z, commit: dd8e92e3dedc}
sources:
  - {id: s1, resource: https://github.com/allada-homelab/agent-harness-marketplace/blob/main/modules/best-practices/CONVENTIONS.md, title: best-practices CONVENTIONS.md (When NOT to apply; Version floors)}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/blob/main/modules/best-practices/tools/rules.py, title: best-practices tools/rules.py (cmd_lint)}
---

# rules.py lints skip Never-only When NOT and prose-only version floors

## Decision

`rules.py lint` checks that each active rule body has the four bold parts, but it
does not test that a "When NOT to apply" section reads "Never. <reason>." nor that a
version named in prose has an `x-bp-requires` floor [^s2]. The quality-lints change
keeps only the past-dated-statement and cross-set duplicate-description warnings,
plus `rules.py quotes` [^s2].

## Why

observed: on main on 2026-12-21, 77 active rules open "When NOT to apply" with
"Never", which CONVENTIONS allows for a rule with no exceptions [^s1].

observed: 59 of 76 rules that name a version in prose have no `x-bp-requires`, and
CONVENTIONS says to skip floors every supported install meets and versions mentioned
in passing [^s1].

observed: a "preview/experimental in prose without a (preview) floor" check hit 21
rules, mostly false positives ("vite preview", "experimental environments"); only
UVP-083 and UVP-025 looked real. A lint on that pattern would be noise.

## Rejected alternatives

- A prose-version floor lint on "preview/experimental": rejected, 21 hits, mostly false
  positives (observed above).

## Revisit when

none recorded

## Verify

- `modules/best-practices/tools/rules.py` :: `body is missing`
