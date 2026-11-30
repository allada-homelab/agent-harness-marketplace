---
type: gotcha
title: Hermes takes modules from a homelab list and copies only skills, agents and bin
description: "Enabling a marketplace module on Hermes: modules.tsv does not reach it. Homelab's seed loop copies only skills, agents and bin, so hook-only modules cannot run there."
tags: [modules, skills, fleet, hermes]
generated: {by: okf-wiki/unknown, at: 2026-11-30T17:00:48Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-11-30T17:00:48Z, commit: 63851c7e0b7f}
sources:
  - {resource: homelab kubernetes/apps/hermes-agent/resources/deployment.yaml (seed-skills init container), id: s1}
  - {resource: "homelab PRs 1050, 1051, 1052", id: s2}
  - {resource: "agent-harness-marketplace PRs 227, 228; tag v0.2.179", id: s3}
---

# Hermes takes modules from a homelab list and copies only skills, agents and bin

## Symptom

A module is enabled in the dotfiles `modules.tsv` fleet, but Hermes never gets it. Or a hook-only module is added to Hermes's list and its guard never fires. Or an agent-dispatching skill fails on Hermes with no `delegate_agent` tool.

## What fails

Hermes reads its module list from a hard-coded `for m in …` loop in the `seed-skills` init container of the homelab repo[^s1]. The loop runs at pod start against the newest `v*` tag. Adding a module there is a homelab PR[^s2], never a dotfiles one. The loop copies only `skills/`, `agents/` and `bin/`. A module with neither (edit-lint, sleep-guard) archives the whole repo when added, so it stays out of the list. No module hook runs on Hermes, and no `bin/` is on PATH.

## What works

Give a hook-only rule to Hermes's own `pre_tool_call` deny list (homelab PR 1051). A skill that drives a CLI gives a skill-relative `./../../bin/<cli>` path and sets the session id by hand[^s3]. An agent-dispatching skill needs a **Hermes** bullet mapping each agent to a `delegate_task` entry whose context is the agent file.

## Why

Hermes has no `delegate_agent` and no module-hook or PATH layer, so the three harness features other modules rely on have no Hermes equivalent. The seed loop is the only install path.

## Verify

- `modules/code-review/skills/code-review/SKILL.md` :: `**Hermes**`
