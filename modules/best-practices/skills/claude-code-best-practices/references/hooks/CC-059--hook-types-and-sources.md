---
type: Best-Practice Rule
title: Know hook types and where hooks come from
description: Know the five hook types and every source hooks merge from (including `allowManagedHooksOnly`).
tags: [configuration, permissions]
x-bp-when: hooks
---

**What.** Hook types are `command`, `http`, `mcp_tool`, `prompt` and
`agent`; only `prompt` and `agent` use model judgment. Hooks come from
settings files, managed settings, plugin `hooks/hooks.json`, and skill or
agent `hooks:` frontmatter, and they merge — unless managed settings set
`allowManagedHooksOnly`. Then only managed hooks, Agent SDK hooks and hooks
from plugins that managed settings force-enable run; user, project and
local hooks, hooks from other plugins and agent-frontmatter hooks are
blocked.

**Why.** A reviewer who checks only `settings.json` misses hooks that
plugins and skills add; an author who expects a project hook to run under
`allowManagedHooksOnly` gets silence.

**How.** When auditing, enumerate every source (settings hierarchy per
[CC-087](CC-087--settings-precedence-permission-order.md), plugins, skill/agent frontmatter) before concluding a
hook is or isn't present.

Source: [settings reference — What runs under `allowManagedHooksOnly`](https://code.claude.com/docs/en/settings-reference#what-runs-under-allowmanagedhooksonly).

**When NOT to apply.** Never — missing any hook source during an audit or
incident leaves active code uninspected.
