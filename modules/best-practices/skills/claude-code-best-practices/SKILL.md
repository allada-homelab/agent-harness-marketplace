---
name: claude-code-best-practices
description: Use when writing, reviewing, or auditing Claude Code configuration or Claude API prompts — CLAUDE.md, AGENTS.md, CLAUDE.local.md, .claude/rules, SKILL.md skills and commands, .claude/agents subagents (worktree isolation, maxTurns, agent-memory), hooks ("if", async, stop_hook_active), Bash sandboxing and permissions in settings.json, output styles, plugin.json and marketplace.json, .mcp.json and MCP tool descriptions, or Messages API calls (prompt caching, output_config.format, tool_search, adaptive thinking, messages.create / messages.stream). Covers the CC- and PROMPT- rule families plus a review procedure. The rule format of this library lives in meta-best-practices.
user-invocable: true
argument-hint: "[paths...]"
---

# Claude Code best practices

A curated rule set for Claude Code configuration (`CC-`) and for prompts
sent to current Claude models through the Messages API (`PROMPT-`). Each
rule has a stable ID and a one-line summary. Full
**What / Why / How / When-not-to-apply** entries live in `./references/`.

To audit a configuration — find the files, apply these rules, calibrate
severity (`high / medium / low / needs-judgment`), and write the report —
follow [`references/review.md`](./references/review.md).

## Start here — read `./references/`, not just the rule index

The rule index below is a **map, not the full guidance** — one-line
summaries omit critical syntax, security boundaries, and exceptions.

1. Run the `## Applicability` checks below to see which artifact tags apply.
2. For an audit, open [`references/review.md`](./references/review.md) first.
3. For every rule you intend to apply or flag, open its `./references/`
   file and read the full **What / Why / How / When NOT to apply** entry —
   never guess config keys, hook patterns, or API fields from the summary.
4. Cite the stable `CC-NNN` or `PROMPT-NNN` ID when explaining a change.

## When to apply this skill

Activate when any of these are true:

- A `CLAUDE.md`, `AGENTS.md`, `.claude/rules/` file, `SKILL.md`, `.claude/agents/` file, output style, `settings.json` hook/sandbox/permission block, `.claude-plugin/plugin.json`, `marketplace.json`, or `.mcp.json` is being written, edited, or reviewed.
- The user asks whether a skill, prompt, hook, subagent, or plugin follows best practices, or invokes `/claude-code-best-practices` to review or audit their setup.
- A skill doesn't trigger or mis-triggers, Claude ignores `CLAUDE.md`, or context cost from instructions is too high.
- A system prompt, `messages.create`, `messages.stream`, or `output_config` call for the Claude API is being written or reviewed.
- The user references a `CC-` or `PROMPT-` rule ID.

## Coverage

Topics the rule index covers, for matching against the task at hand:

- **All instructions & mechanism choice** — conciseness, rationale, positive framing, sparse emphasis, examples/templates, conflict & secret hygiene, choosing `CLAUDE.md` vs rule vs skill vs subagent vs hook vs output style vs plugin.
- **Memory & rules** — `CLAUDE.md` line budget, index pattern, nested loading, compaction preservation, `CODEOWNERS` + `/doctor prompt-audit`, auto memory, `AGENTS.md` loading, `paths:`-scoped rules.
- **Skills, subagents & output styles** — frontmatter validation, invocation flags, `context: fork`, `allowed-tools`, evals, subagent tool minimization, `memory: project`, `isolation: worktree`, `maxTurns`, `keep-coding-instructions`.
- **Hooks, sandboxing & permissions** — lifecycle event selection, `"if":` filters & `"async": true`, untrusted stdin quoting, minimal `pipefail` output, `Stop` `stop_hook_active`, tool-boundary limits, OS Bash sandboxing, settings/permission precedence, hardened `claude -p`.
- **Plugins & MCP** — plugin layout, plugin-root / plugin-data variables, CI validation/eval, CLI-first vs MCP, `${VAR}` expansion & scope override, MCP description truncation caps.
- **Messages API prompts** — XML structure, no prefill, adaptive thinking & `effort`, prompt caching, `output_config.format` (`json_schema`), `defer_loading` + `tool_search`, `task_budget`, API `2026-10-21` `document`/`citations` hygiene, agentic & multi-agent pacing.

## Applicability

| Tag | Applies when | Detect |
|---|---|---|
| `claude-md` | The repo has `CLAUDE.md` or `AGENTS.md` instruction files | `git ls-files -- 'CLAUDE.md' '*/CLAUDE.md' '.claude/CLAUDE.md' 'AGENTS.md' '.claude/AGENTS.md' \| grep -q .` |
| `rules` | The repo defines `.claude/rules/` files | `git ls-files -- '.claude/rules/*.md' '.claude/rules/**/*.md' \| grep -q .` |
| `skills` | The repo authors skills or slash commands | `git ls-files -- '**/SKILL.md' 'SKILL.md' '.claude/commands/*.md' '.claude/commands/**/*.md' \| grep -q .` |
| `subagents` | The repo defines custom subagents or agent memory | `git ls-files -- '.claude/agents/*.md' 'agents/*.md' '.claude/agent-memory/**' \| grep -q .` |
| `hooks` | The repo configures hooks, permissions, or sandboxing | `git ls-files -- '.claude/settings.json' '.claude/settings.local.json' 'hooks/hooks.json' \| grep -q .` |
| `output-styles` | The repo defines custom output styles | `git ls-files -- '.claude/output-styles/*.md' \| grep -q .` |
| `plugins` | The repo ships a Claude Code plugin or marketplace | `git ls-files -- '.claude-plugin/plugin.json' '.claude-plugin/marketplace.json' \| grep -q .` |
| `mcp` | The repo configures MCP servers | `git ls-files -- '.mcp.json' 'mcp.json' \| grep -q .` |
| `mcp-author` | The repo implements an MCP server | `git grep -qE 'FastMCP\|@modelcontextprotocol/sdk\|mcp\.server\|ServerCapabilities' -- '*.py' '*.ts' '*.js' '*.go'` |
| `api-prompts` | The repo calls the Claude Messages API or maintains API prompts | `git grep -qE 'messages\.(create\|stream)\|output_config\|anthropic' -- '*.py' '*.ts' '*.js' '*.go'` |

Rules were last checked on 2026-11-30 against Claude Code v2.1.296, Messages API `2026-10-21`, and Opus/Sonnet/Haiku 5.5 prompting guidance.

## Rules — All instructions

See [`references/instructions.md`](./references/instructions.md).

- **CC-001** — Every line earns its place: cut what Claude can infer from the code, standard conventions, and self-evident advice.
- **CC-002** — Non-obvious constraints state their reason.
- **CC-003** — Say what to do, not only what to avoid — especially for output format.
- **CC-004** — Emphasis (`IMPORTANT`, `MUST`) on at most one or two lines per file; aggressive wording over-triggers on current models.
- **CC-005** — Specific enough to test: name the exact command, file, path or threshold.
- **CC-006** — One term per concept, within a file and across files that load together.
- **CC-007** — No time-conditional statements outside an explicit legacy section.
- **CC-008** — When format matters, provide a template or three to five diverse, concrete examples in `<example>` tags and state how strictly to follow them.
- **CC-009** — Files that load together don't contradict each other.
- **CC-010** — No secrets, credentials or tokens in any instruction file.

## Rules — Choosing the mechanism

See [`references/mechanism.md`](./references/mechanism.md).

- **CC-011** — Choose `CLAUDE.md`, rule, skill, subagent, hook, output style or plugin by when it needs to load.
- **CC-012** — "Every time X, do Y" is a hook, not prose; parse tool JSON safely instead of piping `jq` into `xargs`.
- **CC-013** — "Never do X" is a `PreToolUse` hook, deny rules (covering `Read` and `Grep`), OS Bash sandboxing, or managed settings, not only prose.
- **CC-014** — A procedure longer than about 10 lines moves from `CLAUDE.md` into a skill.
- **CC-016** — Personal preferences stay out of committed project files.
- **CC-018** — Repeated "be shorter" or format instructions become an output style.

## Rules — CLAUDE.md

See [`references/claude-md.md`](./references/claude-md.md).

- **CC-019** — Each `CLAUDE.md` under 200 lines; always-loaded files small in total. _(when: claude-md)_
- **CC-020** — Include what Claude can't guess (commands, quirks, gotchas); exclude file-by-file summaries and what it can learn from code. _(when: claude-md)_
- **CC-021** — `CLAUDE.md` is an index: keep API docs/schemas in skills or links, not inlined or `@path`-imported at launch. _(when: claude-md)_
- **CC-022** — Subdirectory `CLAUDE.md` loads when its directory is touched; use `claudeMdExcludes` to skip unrelated areas in monorepos. _(when: claude-md)_
- **CC-023** — Tell Claude what to preserve when the conversation compacts. _(when: claude-md)_
- **CC-024** — A checked-in `CLAUDE.md` has a `CODEOWNERS` owner and is audited with `/doctor` and `/doctor prompt-audit`. _(when: claude-md)_ _(requires claude-code>=2.1.283)_
- **CC-080** — Auto memory holds one developer's learned corrections; rules the team or CI must follow stay in `CLAUDE.md`. _(when: claude-md)_ _(requires claude-code>=2.1.59)_
- **CC-081** — `AGENTS.md` loads only when no project `CLAUDE.md` or `CLAUDE.local.md` exists; mind double-injection on harnesses like `dsh` when importing `@AGENTS.md`. _(when: claude-md)_ _(requires claude-code>=2.1.277)_

## Rules — Rule files

See [`references/rules.md`](./references/rules.md).

- **CC-025** — Scope rules with `paths:`; an unscoped rule loads in every session like `CLAUDE.md`. _(when: rules)_
- **CC-026** — One short concern per rule file. _(when: rules)_
- **CC-027** — A cross-cutting concern is one path-scoped rule, not copies in several nested `CLAUDE.md` files. _(when: rules)_
- **CC-028** — Only unscoped rules and the project-root `CLAUDE.md` are re-injected after compaction; scoped rules and nested `CLAUDE.md` reload on touch. _(when: rules)_

## Rules — Skills and commands

See [`references/skills.md`](./references/skills.md).

- **CC-029** — Frontmatter starts on line 1 and parses; malformed YAML silently disables auto-invocation. _(when: skills)_
- **CC-030** — Frontmatter field names are spelled exactly; unknown fields are silently ignored. _(when: skills)_
- **CC-031** — `name`: at most 64 lowercase-hyphen characters, no reserved words, not vague; no `synced` or `anthropic-skills` folder. _(when: skills)_
- **CC-032** — `description`: third person, what and when in the user's words, key use case first, no overlap with other skills. _(when: skills)_
- **CC-033** — New commands are skill folders, not `.claude/commands/` files. _(when: skills)_
- **CC-034** — Skills that deploy, commit, push, send, delete or spend set `disable-model-invocation: true`. _(when: skills)_
- **CC-035** — Background-knowledge skills set `user-invocable: false`. _(when: skills)_
- **CC-036** — `context: fork` only for self-contained task bodies; mind `background` and its narrower tools. _(when: skills)_
- **CC-037** — `paths:` limits a skill's auto-activation to matching files. _(when: skills)_
- **CC-038** — Body under 500 lines with the most important instructions first; compaction keeps only the first 5,000 tokens. _(when: skills)_
- **CC-039** — Phrase guidance as standing instructions that cover the whole task. _(when: skills)_
- **CC-040** — Freedom matches risk: exact commands for fragile steps, heuristics for judgment. _(when: skills)_
- **CC-041** — One default approach with an escape hatch, not a menu. _(when: skills)_
- **CC-042** — Multi-step workflows get a checklist and a validate-fix-repeat loop. _(when: skills)_
- **CC-044** — Supporting files linked one level deep with what and when; tables of contents over 100 lines. _(when: skills)_
- **CC-045** — Scripts: say run or read, handle errors, explain constants, state dependencies, use the skill-directory variable (or skill-relative paths for portable skills). _(when: skills)_
- **CC-046** — Name MCP tools by their fully qualified `mcp__<server>__<tool>` names. _(when: skills)_
- **CC-047** — Keep `allowed-tools` narrow (comma-separated or YAML list); a broad grant in a committed skill is a security finding. _(when: skills)_
- **CC-048** — Injected commands are deterministic, fast and pre-approved; a failure aborts the invocation. _(when: skills)_
- **CC-049** — At least three evals, each run with the skill on and off. _(when: skills)_
- **CC-050** — Test triggering in both directions on every model the skill runs on. _(when: skills)_

## Rules — Subagents

See [`references/subagents.md`](./references/subagents.md).

- **CC-051** — A subagent's description says when to delegate to it. _(when: subagents)_
- **CC-052** — `tools` is the minimum needed; reviewers and researchers are read-only. _(when: subagents)_
- **CC-053** — The body is self-contained; the subagent doesn't see the conversation. _(when: subagents)_
- **CC-054** — The body specifies the return format; only the final message returns. _(when: subagents)_
- **CC-055** — Delegate for isolation or parallelism, not for history-dependent work; damp over-delegation where the model needs it. _(when: subagents)_
- **CC-056** — Review subagents report correctness and requirement gaps, not style. _(when: subagents)_
- **CC-057** — `skills:` preloads full skill content; list only skills the subagent uses. _(when: subagents)_
- **CC-083** — A recurring subagent gets `memory: project` for notes that persist across runs; it adds `Read`/`Write`/`Edit` and does nothing while auto memory is off. _(when: subagents)_ _(requires claude-code>=2.1.33)_
- **CC-086** — Isolate parallel writer subagents with `isolation: worktree` and bound every custom subagent with `maxTurns`. _(when: subagents)_

## Rules — Hooks, sandboxing, and permissions

See [`references/hooks.md`](./references/hooks.md).

- **CC-058** — Match the hook event to the lifecycle point (`PreToolUse` exit 2, `PostToolUse`, `Stop`, `SessionStart`, `PreCompact`) with tight command matching. _(when: hooks)_
- **CC-059** — Know the five hook types and every source hooks merge from (including `allowManagedHooksOnly`). _(when: hooks)_
- **CC-060** — Synchronous hooks are fast; `/doctor` flags slow ones. _(when: hooks)_
- **CC-061** — Hook input is untrusted: extract with `jq`, quote and validate it, never interpolate unquoted into a shell. _(when: hooks)_
- **CC-062** — Hook output is minimal; cap output and use `set -o pipefail` so pipes never mask failures. _(when: hooks)_
- **CC-063** — A `Stop` hook checks `stop_hook_active` from stdin, prints an actionable message, and gives a realistic way to pass. _(when: hooks)_
- **CC-064** — Allow specific commands, deny sensitive paths across both `Read` and `Grep` (`Read` deny alone does not block `Bash`/`Grep`), and pair with Bash sandboxing. _(when: hooks)_
- **CC-065** — Unattended `claude -p` runs use `--bare`, `--permission-mode dontAsk`, explicit `--allowedTools`, `--max-turns`, `--max-budget-usd`, and `--output-format json --json-schema`. _(when: hooks)_
- **CC-084** — Filter tool hooks with `"if":` permission patterns and mark non-blocking side-effect hooks `"async": true`. _(when: hooks)_
- **CC-085** — Enable OS-level Bash sandboxing (`sandbox.enabled`, `autoAllowBashIfSandboxed`, `network.allowedDomains`, minimal `excludedCommands`) for real filesystem and network isolation. _(when: hooks)_
- **CC-087** — Know settings precedence (managed > CLI > project local > project > user) and permission evaluation order (`deny` > `ask` > `allow`). _(when: hooks)_

## Rules — Output styles

See [`references/output-styles.md`](./references/output-styles.md).

- **CC-066** — A custom output style drops the coding instructions unless it sets `keep-coding-instructions: true`. _(when: output-styles)_
- **CC-067** — Keep `--append-system-prompt` short. _(when: output-styles)_

## Rules — Plugins and marketplaces

See [`references/plugins.md`](./references/plugins.md).

- **CC-068** — Manifest in `.claude-plugin/`; component folders at the plugin root. _(when: plugins)_
- **CC-069** — Make a plugin only to share a setup across repositories or people. _(when: plugins)_
- **CC-070** — Every enabled plugin's skill, agent and command descriptions cost context every turn. _(when: plugins)_
- **CC-071** — Plugin paths use the plugin-root variable; state that survives updates uses the plugin-data variable. _(when: plugins)_
- **CC-072** — Plugin skills are namespaced `/plugin:skill`. _(when: plugins)_
- **CC-073** — `claude plugin validate` passes and `claude plugin eval` gates CI against its no-plugin baseline. _(when: plugins)_ _(requires claude-code>=2.1.269)_
- **CC-074** — A plugin runs as the user: minimal hooks, no needless network calls, no secrets. _(when: plugins)_
- **CC-075** — Marketplaces have `marketplace.json` and versioned releases. _(when: plugins)_

## Rules — MCP servers

See [`references/mcp.md`](./references/mcp.md).

- **CC-076** — Prefer an installed CLI where it covers the need. _(when: mcp)_
- **CC-077** — Disconnect unused MCP servers; check per-tool cost with `/context all`. _(when: mcp)_
- **CC-078** — Pair each MCP server with a skill that teaches how to use it. _(when: mcp)_
- **CC-079** — Use `${VAR}` expansion for secrets in committed `.mcp.json` and remember MCP scopes override rather than merge. _(when: mcp)_
- **CC-082** — MCP server authors: keep server instructions and tool descriptions short with critical text first; Claude Code cuts them at 4,096 characters (16,384 via tool search). _(when: mcp-author)_

## Rules — API prompts

See [`references/prompts.md`](./references/prompts.md).

- **PROMPT-001** — Pass the colleague test. _(when: api-prompts)_
- **PROMPT-002** — XML tags separate instructions, context, examples and inputs; long documents first, query last. _(when: api-prompts)_
- **PROMPT-003** — No prefilled final assistant turn; it returns a 400 from the 4.6 models on. _(when: api-prompts)_
- **PROMPT-004** — Adaptive thinking and `effort`; `budget_tokens` returns a 400 from 4.7 on. _(when: api-prompts)_
- **PROMPT-005** — Opus 5.5: thinking always on, start at `medium` effort, leave `max_tokens` headroom. _(when: api-prompts)_
- **PROMPT-006** — Don't ask for reasoning in the response; read summarized thinking. _(when: api-prompts)_
- **PROMPT-007** — Remove legacy steering the target model's guidance names: aggressive tool prompting, and model-specific verification and "think carefully" lines. _(when: api-prompts)_
- **PROMPT-008** — Tune verbosity and progress updates per model. _(when: api-prompts)_
- **PROMPT-009** — Change effort per message (beta header `mid-conversation-output-config-2026-07-01`, supported models only); a top-level change invalidates the cache. _(when: api-prompts)_
- **PROMPT-010** — Keep history append-only; append mid-conversation `system` messages instead of mutating prefix turns. _(when: api-prompts)_
- **PROMPT-011** — Wrap pasted content in `<pasted_content>` tags with a random ID, explained in the system prompt. _(when: api-prompts)_
- **PROMPT-012** — Say whether to act or advise. _(when: api-prompts)_
- **PROMPT-013** — Require confirmation before destructive, irreversible or visible actions; forbid `--no-verify`. _(when: api-prompts)_
- **PROMPT-014** — Keep scope minimal; validate only at system boundaries. _(when: api-prompts)_
- **PROMPT-015** — Ask for a general solution; never hard-code to tests. _(when: api-prompts)_
- **PROMPT-016** — Investigate before answering; never speculate about unopened code. _(when: api-prompts)_
- **PROMPT-017** — Clean up temporary files. _(when: api-prompts)_
- **PROMPT-018** — Keep long-horizon state in files and git. _(when: api-prompts)_
- **PROMPT-019** — A text-only `end_turn` is not completion; nudge on open items, at most two or three times. _(when: api-prompts)_
- **PROMPT-020** — Parallel tool calls for independent operations; never guess parameters. _(when: api-prompts)_
- **PROMPT-021** — Omit `temperature`, `top_p` and `top_k`: Claude 4.7 and later accept only the defaults, and API version `2026-10-21` rejects them on every model. _(when: api-prompts)_
- **PROMPT-022** — Cap a whole agentic loop with the advisory `output_config.task_budget` (beta); `max_tokens` stays the hard per-request limit. _(when: api-prompts)_
- **PROMPT-023** — Opus 5.5 multi-app agents: tell the model to explore the connected apps before acting. _(when: api-prompts)_
- **PROMPT-024** — Opus 5.5 multiagent harnesses: append `elapsed 340s / 1200s` (or elapsed time plus one "time matters" sentence) to each message so the team parallelizes and finishes sooner; the budget is advisory. _(when: api-prompts)_
- **PROMPT-025** — Enable prompt caching (`cache_control: {"type": "ephemeral"}` or explicit breakpoints) and order static prefix (`tools` -> `system` -> context) before dynamic turns. _(when: api-prompts)_
- **PROMPT-026** — Use `output_config.format` (`type: "json_schema"`) for structured JSON outputs, replacing prefill and deprecated `output_format`. _(when: api-prompts)_
- **PROMPT-027** — Set `defer_loading: true` on non-core tools and pair with server-side `tool_search` for large API tool catalogs. _(when: api-prompts)_
- **PROMPT-028** — Under API `2026-10-21`, never emit `document` blocks in `assistant` turns and strip non-empty `citations` arrays on `user`-turn text blocks. _(when: api-prompts)_
