---
type: gotcha
title: Hermes takes the modules whose plugin.json names hermes, and copies only skills, agents and bin
description: "Enabling a marketplace module on Hermes: modules.tsv does not reach it. Its pod seeds modules whose plugin.json names hermes, only skills, agents and bin; a hook-only one must not."
tags: [modules, skills, fleet, hermes]
generated: {by: okf-wiki/unknown, at: 2026-11-30T17:00:48Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-11-30T17:00:48Z, commit: 63851c7e0b7f}
  - {by: okf-wiki/unknown, at: 2026-12-29T19:17:19Z, commit: 6ff24233f997}
  - {by: okf-wiki/unknown, at: 2026-12-29T20:13:30Z, commit: b31282a8c696}
sources:
  - {resource: homelab kubernetes/apps/hermes-agent/resources/deployment.yaml (seed-skills init container), id: s1}
  - {resource: "homelab PRs 1050, 1051, 1052", id: s2}
  - {resource: "agent-harness-marketplace PRs 227, 228; tag v0.2.179", id: s3}
  - {resource: "homelab PR 1738 (module list from the manifests; agent-harness-marketplace PR 449, tag v0.2.366)", id: s4}
---

# Hermes takes the modules whose plugin.json names hermes, and copies only skills, agents and bin

## Symptom

A module is enabled in the dotfiles `modules.tsv` fleet, but Hermes never gets it. Or a hook-only module names `hermes` and its guard never fires. Or an agent-dispatching skill fails on Hermes with no `delegate_agent` tool.

## What fails

The `seed-skills` init container of the homelab repo takes every module whose `modules/<m>/plugin.json` names `hermes` under `harnesses`[^s4]; before homelab PR 1738 the list was hard-coded there[^s1][^s2]. It runs at pod start against the newest `v*` tag that the desktop's clone has fetched, so a change needs the tag, a `git fetch --tags` there and a pod restart. `modules.tsv` has no part in it. The loop copies only `skills/`, `agents/` and `bin/`. A module with none of them (edit-lint, sleep-guard) would archive the whole repo, so it must not name `hermes`. No module hook runs on Hermes, and no `bin/` is on PATH.

## What works

To add or drop a module, change `harnesses` in its `plugin.json` and run `bin/render.py --write`. Give a hook-only rule to Hermes's own `pre_tool_call` deny list (homelab PR 1051). A skill that drives a CLI gives a skill-relative `./../../bin/<cli>` path and sets the session id by hand[^s3]. An agent-dispatching skill needs a **Hermes** bullet mapping each agent to a `delegate_task` entry whose context is the agent file.

## Why

Hermes has no `delegate_agent` and no module-hook or PATH layer, so the three harness features other modules rely on have no Hermes equivalent. The seed loop is the only install path.

## Verify

- `bin/render.py` :: `"hermes": "hermes-agent"`
- `modules/code-review/skills/code-review/SKILL.md` :: `**Hermes**`
