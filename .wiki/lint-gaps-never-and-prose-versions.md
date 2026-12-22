---
type: decision
title: rules.py lints skip Never-only When NOT and prose-only version floors
description: rules.py lint does not flag a Never-only When NOT section or a prose version without x-bp-requires; CONVENTIONS allows the first and skips passing mentions of the second, so no lint is added.
tags: [best-practices, lint]
generated: {by: okf-wiki/unknown, at: 2026-12-21T15:19:53Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T12:06:18Z, commit: dd8e92e3dedc}
  - {by: okf-wiki/unknown, at: 2026-12-21T15:19:53Z, commit: 8b6063224611}
sources:
  - {id: s1, resource: https://github.com/allada-homelab/agent-harness-marketplace/blob/main/modules/best-practices/CONVENTIONS.md, title: best-practices CONVENTIONS.md (When NOT to apply; Version floors)}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/blob/main/modules/best-practices/tools/rules.py, title: best-practices tools/rules.py (cmd_lint)}
  - {id: s3, resource: https://github.com/astral-sh/uv/blob/0.14.0/changelogs/0.10.x.md, title: uv 0.14.0 changelogs/0.10.x.md (extra-build-dependencies stable)}
  - {id: s4, resource: https://github.com/astral-sh/uv/blob/0.14.0/changelogs/0.8.x.md, title: uv 0.14.0 changelogs/0.8.x.md (uv auth added in 0.8.15)}
  - {id: s5, resource: https://github.com/astral-sh/uv/blob/0.14.0/docs/concepts/authentication/cli.md, title: uv 0.14.0 docs/concepts/authentication/cli.md (native-auth preview)}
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
rules, mostly false positives ("vite preview", "experimental environments"). Checked on
2026-12-21, none of the 21 was a real gap; the two that looked real, UVP-083 and
UVP-025, were false positives too.

observed: uv 0.14.0 changelogs/0.10.x.md:11 says "`add-bounds` and
`extra-build-dependencies` settings are now stable" [^s3], so UVP-083's
`x-bp-requires: uv>=0.10.0` floor and its "preview below 0.10.0" note are already right.

observed: `uvx uv@0.14.0 auth login <host> --username alice --password -` stores
credentials with no preview warning, and `uv auth` was added in 0.8.15 [^s4], so
UVP-025's `uv auth login` advice needs neither a preview label nor a floor. Its
encrypted-backend caveat still matches uv 0.14.0, which calls it preview ("can be
enabled with `UV_PREVIEW_FEATURES=native-auth`") [^s5].

## Rejected alternatives

- A prose-version floor lint on "preview/experimental": rejected. Its 21 hits held 0 real
  gaps on review (2026-12-21), so the lint would have had no true positives.

## Revisit when

none recorded

## Verify

- `modules/best-practices/tools/rules.py` :: `body is missing`
