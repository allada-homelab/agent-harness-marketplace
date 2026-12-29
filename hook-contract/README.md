> **The executable corpus and its fixtures moved** (2026-09-07) to
> the maintainer's harness layer (private), beside pi's hook runner, which is
> harness foundation now (see this
> repo's `README.md`). This file remains the author-facing contract: what a
> module's `hooks/hooks.json` may contain and how each event maps onto
> pi. `events.json` beside this file is the list `bin/check.sh` validates a
> module's event keys against.

# The hook contract

A module ships **one** `hooks/hooks.json` in Claude Code's shape, and it runs on
Claude Code and pi. Claude reads the file natively. On pi a generic
runner (installed as harness foundation, not as a marketplace module) reads
the same file and maps each event onto pi's native seam. The
conformance corpus the runner is held to, and the fixtures it invokes, live
beside the runner (link above); this file is the contract itself.

## Manifest

```json
{
  "hooks": {
    "PreToolUse": [
      { "matcher": "Bash|Write", "hooks": [ { "type": "command", "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/gate.py\"", "timeout": 10 } ] }
    ]
  }
}
```

- Only `"type": "command"` handlers are portable. `http`, `mcp_tool`, `prompt`
  and `agent` handlers are Claude-only; the runner skips them with one stderr line.
- `matcher` is a regex over the **Claude** tool name (`Bash`, `Read`, `Write`,
  `Edit`, `Grep`, `Glob`, `Agent`, `Skill`, `WebFetch`, …). The runner translates
  pi's native tool name to the Claude name before matching (table below);
  an unknown native tool is matched under its own name. Omitted or `""` matches
  everything.
- `${CLAUDE_PLUGIN_ROOT}` expands to the module directory. `${CLAUDE_PROJECT_DIR}`
  expands to the project root. No other placeholder is portable.
- `timeout` is seconds, default 60. A timed-out handler is a **failed** handler.

## Process contract

- The event JSON is written to the handler's **stdin**.
- Exit `0`: proceed. Stdout is parsed as JSON if it parses; a
  `hookSpecificOutput` object is honored (below); any other text is ignored.
- Exit `2`: **block**. Stderr is the reason shown to the model. pi honors it on
  `PreToolUse` and `Stop`, and drops a block from `PostToolUse` or `UserPromptSubmit`:
  use `additionalContext` there.
- Any other exit, a crash, or a timeout: the handler **failed**. The runner fails
  **open and loud** — the action proceeds, one line goes to `process.stderr`.

Common stdin fields: `session_id`, `cwd`, `hook_event_name`. Per event:

| Event | Extra stdin fields | Honored stdout |
|---|---|---|
| `SessionStart` | `source`: `startup`, `resume`, `clear` or `fork` | `hookSpecificOutput.additionalContext` |
| `UserPromptSubmit` | `prompt` | `hookSpecificOutput.additionalContext` |
| `PreToolUse` | `tool_name`, `tool_input` | `hookSpecificOutput.permissionDecision: "deny"` + `permissionDecisionReason`; `hookSpecificOutput.updatedInput` (rewrite); `hookSpecificOutput.additionalContext` |
| `PostToolUse` | `tool_name`, `tool_input`, `tool_response` | `hookSpecificOutput.additionalContext` |
| `Stop` | `stop_hook_active`, `last_assistant_message` | top-level `{"decision": "block", "reason": "…"}` |

`tool_input` is the Claude shape: `Bash → {command, run_in_background?}`
(the flag is present only when the call set it; pi's bash has no background
mode, so it never sends it), `Read → {file_path}`,
`Write → {file_path, content}`, `Edit → {file_path, old_string, new_string}`,
`Grep → {pattern, path}`, `Glob → {pattern, path}`. When the native edit call
carries several edits (pi's `edits[]`), `Edit` additionally carries
`edits: [{old_string, new_string}, …]` and the flat fields describe the first
one; a rewrite that returns `edits` replaces the whole list, a rewrite that
returns only the flat fields rewrites the first. `tool_response` for
`PostToolUse` is the tool's text output as a string, else the native result
serialized as JSON.

## Event mapping

| Claude event | pi seam | Fidelity |
|---|---|---|
| `SessionStart` | `session_start` | full |
| `UserPromptSubmit` | `before_agent_start` (inject a message) | full |
| `PreToolUse` | `tool_call` (block or rewrite; context is added to that call's result) | full |
| `PostToolUse` | `tool_result` | full |
| `Stop` | `agent_before_settle` (pi 0.87+): the reason joins the conversation and pi makes one more request | full; pi stops honoring blocks after 8 in one run |

Tool-name translation (pi → Claude): `bash→Bash read→Read write→Write
edit→Edit grep→Grep find/glob→Glob`. Everything else keeps its native name.
Argument names: pi's `path` and `edits[{oldText,newText}]` become Claude's
`file_path`, `old_string` and `new_string`.

## Corpus

`corpus.json` is a list of cases. Each case gives the manifest, the native
event as the harness would see it, and the expected outcome. The runner's test
suite loads every case whose `harness` list includes it, feeds the native event
through the runner's mapping with the fixture script actually executed, and
asserts the outcome:

- `outcome`: `allow` (unchanged), `deny` (with `reason` containing the given
  substring), `rewrite` (with `updatedInput`), `context` (with the given
  `additionalContext` substring), `stop-block` (with `reason`), or
  `failed-open` (proceeds AND a line containing `hook-runner` on stderr).
- `stdin` lists key/value pairs the fixture must have
  received, proving the translation happened. Every fixture writes the event it
  saw to the path in `HOOK_CONTRACT_ECHO`, so a test asserts stdin without
  altering the handler list.

Fixtures are Python 3 stdlib scripts so the corpus runs anywhere the harness runs.
