---
type: gotcha
title: Hermes loads only Agent Plugins 1.0.0; bumping plugin.json to 1.1.0 rejects the module
description: Bumping SCHEMA in bin/render.py to Agent Plugins 1.1.0 makes Hermes reject modules as unsupported; keep 1.0.0, since Hermes v1.0.7 and v1.1.2 check the exact $schema.
tags: [hermes, modules, hooks]
triggers:
  paths: [bin/render.py]
generated: {by: okf-wiki/unknown, at: 2026-12-29T16:47:11Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-29T16:47:11Z, commit: d88d14973d1e}
  - {by: okf-wiki/unknown, at: 2026-12-29T19:17:19Z, commit: 6ff24233f997}
sources:
  - {resource: https://github.com/NousResearch/hermes-agent/blob/v1.0.7/hermes_cli/agent_plugins.py (Hermes v1.0.7), id: s1}
  - {resource: "https://agent-plugins.org/specification.md (Agent Plugins 1.1.0, section 7.3)", id: s2}
---

# Hermes loads only Agent Plugins 1.0.0; bumping plugin.json to 1.1.0 rejects the module

## Symptom

After a module's root `plugin.json` moves to `$schema` 1.1.0, Hermes refuses the module with `plugin.json declares an unsupported or missing Agent Plugins schema`[^s1].

## What fails

Hermes compares `$schema` with the exact 1.0.0 identifier and rejects anything else[^s1]. v1.1.2 keeps the same constant and check. The 1.1.0 `hooks.json` cannot carry our hooks: a handler has only `command`, `args` and `extensions` (no `matcher`, no `timeout`), and a nonzero exit is a handler failure, not a block, so `sleep-guard`'s exit-2 block has no portable form[^s2].

## What works

Keep every root `plugin.json` at 1.0.0 until Hermes accepts 1.1.0. The v1.0.7 loader, run on all 21 modules as shipped, accepted 21 of 21 with every skill found. The same `pr-flow` manifest with only `$schema` changed to 1.1.0 was rejected; at 1.0.0 with an added `extensions` block it was accepted, so extra module metadata can live there[^s1]. It does since PR #449: `harnesses` and Claude's `userConfig` sit under `extensions` → `io.github.allada-homelab`, and Hermes loads all 21 manifests. Keep hooks in `hooks/hooks.json` in Claude's shape. The v1.0.7 portable loader reads `skills/` and `mcp.json` and never mentions hooks, so module hooks do not load on Hermes that way[^s1].

## Why

Observed: Hermes v1.0.7 `hermes_cli/agent_plugins.py` lines 46 and 239-240 perform the exact-match check[^s1]. Observed: Agent Plugins 1.1.0 section 7.3 defines the handler shape and exit-status rule above[^s2]. Observed: running that loader on the `pr-flow` manifest, changing the version and the `extensions` block one at a time; only the version is refused.

## Verify

- `bin/render.py` :: `SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"`
