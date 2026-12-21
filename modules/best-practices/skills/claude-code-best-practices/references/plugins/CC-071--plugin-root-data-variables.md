---
type: Best-Practice Rule
title: Plugin paths use `${CLAUDE_PLUGIN_ROOT}`; state uses `${CLAUDE_PLUGIN_DATA}`
description: Plugin paths use the plugin-root variable; state that survives updates uses the plugin-data variable.
tags: [packaging, filesystem]
x-bp-when: plugins
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:11.916479Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:11.916479Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Paths in a plugin's hooks and MCP config use
`${CLAUDE_PLUGIN_ROOT}` and stay inside the plugin folder, never climbing
out with `../`. State that must survive plugin updates goes in
`${CLAUDE_PLUGIN_DATA}`.

**Why.** The plugin's install location isn't fixed and changes on
update; a relative or hardcoded path breaks. Data written inside the
plugin root is lost on update. (`${CLAUDE_PLUGIN_DATA}` itself is deleted
when the plugin is uninstalled from its last location, unless
`--keep-data` is passed.) A hook that reaches out of its plugin folder with
`../` also fails in cloud sessions, which load plugins from a repository's
`.claude/skills`, and can block shell commands there; plugin loading also
skips some unsafe paths and links in a plugin's folder.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added support for cloud sessions loading the plugins and mods in a repository's `.claude/skills`; a hook that reaches out of its plugin's folder with `../` fails there and can block shell commands

**How.**

```json
{ "type": "command", "command": "${CLAUDE_PLUGIN_ROOT}/hooks/format.sh" }
```

Check for escapes with `grep -n '\.\./' hooks/hooks.json .mcp.json`.
Observed on Claude Code 2.1.353: `claude plugin validate --strict` passes a
hook command `"${CLAUDE_PLUGIN_ROOT}"/../outside.sh` without flagging the
escape, so the grep is the check. The cloud failure itself was not
reproduced.

**When NOT to apply.** Never hardcode install paths inside a plugin —
plugin directories move across machines and version upgrades.
