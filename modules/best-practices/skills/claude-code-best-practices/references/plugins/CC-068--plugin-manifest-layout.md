---
type: Best-Practice Rule
title: Manifest in `.claude-plugin/`, components at the root
description: Manifest in `.claude-plugin/`; component folders at the plugin root.
tags: [packaging, configuration]
x-bp-when: plugins
---

**What.** The optional manifest is `.claude-plugin/plugin.json` (`name`
is its only required key; `version` and `description` are optional).
Component folders — `skills/`, `agents/`, `hooks/hooks.json`, `.mcp.json`
— sit at the plugin root, not inside `.claude-plugin/`.

**Why.** Components placed inside `.claude-plugin/` aren't discovered;
the plugin installs and does nothing.

**How.**

```text
my-plugin/
  .claude-plugin/plugin.json
  skills/<name>/SKILL.md
  agents/<name>.md
  hooks/hooks.json
```

**When NOT to apply.** Never — Claude Code's plugin loader only discovers
components at the plugin root, so placing them under `.claude-plugin/`
always silently disables them.
