---
type: Best-Practice Rule
title: Plugin paths use `${CLAUDE_PLUGIN_ROOT}`; state uses `${CLAUDE_PLUGIN_DATA}`
description: Plugin paths use the plugin-root variable; state that survives updates uses the plugin-data variable.
tags: [packaging, filesystem]
x-bp-when: plugins
---

**What.** Paths in a plugin's hooks and MCP config use
`${CLAUDE_PLUGIN_ROOT}`. State that must survive plugin updates goes in
`${CLAUDE_PLUGIN_DATA}`.

**Why.** The plugin's install location isn't fixed and changes on
update; a relative or hardcoded path breaks. Data written inside the
plugin root is lost on update. (`${CLAUDE_PLUGIN_DATA}` itself is deleted
when the plugin is uninstalled from its last location, unless
`--keep-data` is passed.)

**How.**

```json
{ "type": "command", "command": "${CLAUDE_PLUGIN_ROOT}/hooks/format.sh" }
```

**When NOT to apply.** Never hardcode install paths inside a plugin —
plugin directories move across machines and version upgrades.
