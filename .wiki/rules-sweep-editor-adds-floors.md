---
type: gotcha
title: rules-sweep editors add x-bp-requires floors to pre-existing rules
description: rules-sweep editors add x-bp-requires floors to old rules from changelog lines, so audits skip them on older clients; review each editor's frontmatter diff before merge.
tags: [best-practices-maintainer, rules-sweep]
generated: {by: okf-wiki/unknown, at: 2026-12-21T12:06:22Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T12:06:22Z, commit: dd8e92e3dedc}
sources:
  - {id: s1, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/308, title: "PR #308 Apply uv, python and Claude Code delta sweeps (best-practices 0.28.0)"}
---

# rules-sweep editors add x-bp-requires floors to pre-existing rules

## Symptom

observed: applying the Claude Code v2.1.296 to v2.1.353 delta ledger, a Sonnet editor
added `x-bp-requires` claude-code>=2.1.299 and >=2.1.346 to CC-031, CC-046 and CC-048.
These rules predate those releases, and the ledger had no floor for them [^s1].

## What fails

A floor on a rule that predates the release makes an audit skip it on older clients,
so the rule goes unchecked there. The three floors were removed in review [^s1].

observed: editors may leave `x-bp-when` on a broader tag when the Applicability row
is missing. CC-065 and CC-091 used `hooks` until the `headless` and `sparse-worktree`
rows were added [^s1].

## What works

Keep a floor only on a new rule, or on a rule whose behaviour the new release changed.
Review each editor's frontmatter diff before merge. A swap of a single-use ledger tag
for an existing tag is fine [^s1].

## Why

observed: the ledger gave no floor for CC-031, CC-046 or CC-048 [^s1].

Inferred: the editor takes the release that changed a rule's area as that rule's floor.
Confirm by re-running one editor on a ledger row with no floor and reading its frontmatter diff.

## Verify

- `modules/best-practices-maintainer/skills/rules-sweep/SKILL.md` :: `Bump the module version`
