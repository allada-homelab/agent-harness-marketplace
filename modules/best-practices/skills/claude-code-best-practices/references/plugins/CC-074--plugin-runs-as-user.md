---
type: Best-Practice Rule
title: A plugin runs as the user
description: "A plugin runs as the user: minimal hooks, no needless network calls, no secrets."
tags: [least-privilege, secrets, network]
x-bp-when: plugins
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:44.765757Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:32.792168Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:44.765757Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Keep hooks minimal, make no unnecessary network calls, and
commit no secrets ([CC-010](../instructions/CC-010--no-secrets-in-instructions.md),
[REPO-012](../../../repo-best-practices/references/hooks-and-bots/REPO-012--push-protection-secret-scanning.md)).

**Why.** A plugin's hooks and servers run with the user's permissions on
their machine; every user who enables it inherits whatever they do.

Source: https://code.claude.com/docs/en/plugins
> **Permissions**: what the plugin runs, it runs as you.

Source: https://code.claude.com/docs/en/plugins
> Whatever the tier, a plugin you install can run code with your user privileges.

**How.** Review a plugin's `hooks/hooks.json` and `.mcp.json` before
enabling it, as you would a dependency's install script.

**When NOT to apply.** Never — plugins execute with the installing user's
local privileges, so hooks and bundled servers must always be audited and
kept minimal.
