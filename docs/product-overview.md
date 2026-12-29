# Product Overview: `agent-harness-marketplace`

> **Snapshot:** Grounded in `allada-homelab/agent-harness-marketplace` at `origin/main` (`f6f2fdd5`, tag `v0.2.365`).

---

## 1. Product Vision & Purpose

**One content tree, every coding agent harness.**

`agent-harness-marketplace` is a modular catalog of reusable AI-agent capabilities—skills, slash commands, subagents, lifecycle hooks, multi-agent workflows, CLI shims, and MCP server declarations—authored **once** in a harness-neutral layout and distributed natively across **Claude Code**, **pi**, **dsh**, **Agent Plugins v1** clients (Cursor, Codex, Copilot, Kiro, VS Code), and (increasingly) **Hermes Agent**.

### The Problem It Solves

Teams and power users rarely rely on a single AI coding harness. Different tasks call for different runtimes: Claude Code for deep interactive development, pi for lightweight/local-model runs, dsh for server/profile-driven automation, and Hermes for persistent sandboxed/remote agents. Without a shared distribution layer:

- Every harness invents its own manifest, skill loader, hook API, subagent schema, and tool-naming vocabulary.
- Maintaining parallel copies of prompts, guardrails, and review rubrics causes silent drift—a guardrail fixed in Claude Code never reaches pi, dsh, or Hermes.
- Upstream plugins (e.g., Anthropic's official Claude plugins) bake in Claude-only assumptions (model tiers, `CLAUDE.md`-only instructions, `allowed-tools` restrictions that vanish on other harnesses, hardcoded house styles).

### Product Intent

1. **Author once, run everywhere with explicit fidelity:** Share declarative content (`SKILL.md`, `agents/*.md`, `hooks/hooks.json`, `workflows/*.workflow.js`, `mcp.json`, `bin/`) across harnesses, and document exact fidelity trade-offs where runtimes diverge rather than failing silently.
2. **Separate content from harness plumbing:** Keep this repository pure, public, user-facing content. Runtime bridges (skill loaders, hook runners, agent/workflow dispatchers) live in each consumer's harness layer—never mixed into publishable modules.
3. **Enforce portability mechanically:** Treat cross-harness compatibility as a CI-enforced contract (`bin/check.sh`, conformance suites, and live npm smoke tests), not a wiki guideline.
4. **Ship continuously with low operator friction:** Automate version verification, catalog generation, Git release tagging, and downstream fleet pin bumps whenever a module changes.

---

## 2. Product Boundaries (In Scope vs. Non-Goals)

| In Scope (This Repo Owns) | Out of Scope (Explicit Non-Goals) |
|---|---|
| Declarative modules under `modules/<name>/` (`skills/`, `agents/`, `hooks/`, `workflows/`, `bin/`, `mcp.json`) | In-process harness plugins (`extensions/`, `lib/` are forbidden by `tests/conformance/`) |
| Author-facing cross-harness contracts ([`docs/authoring.md`](authoring.md), [`hook-contract/`](../hook-contract/README.md), [`agent-contract/`](../agent-contract/README.md), [`workflow-contract/`](../workflow-contract/README.md)) | Executable bridge implementations and host configuration (owned by each consumer's harness layer and deployment configuration) |
| Generated multi-harness manifests & catalog ([`modules/index.yaml`](../modules/index.yaml), `modules/*/plugin.json`, `modules/*/.mcp.json`) | Fleet enablement, per-machine toggles, or secrets (private paths, RFC1918 addresses, and private hostnames fail CI) |
| Deterministic validation, unit tests, real-harness smoke tests, and automated `vX.Y.Z` tagging | Installing modules onto machines or restarting running agent services |

---

## 3. Target Personas

1. **Multi-Harness Fleet Operator (Primary):** Runs Claude Code, pi, dsh, and Hermes across workstations and remote/containerized infrastructure. Needs identical git workflows, safety hooks, coding standards, and repo memory everywhere, updated automatically via pinned tags.
2. **Module Author / Maintainer:** Builds new workflows, ports official Claude plugins, or updates domain rule libraries. Needs clear contracts, single-command verification (`bin/check.sh`), and automated release/fleet pairing.
3. **External / Open-Source Consumer:** Installs individual modules (or the full catalog) into their own Claude Code, pi, dsh, Cursor, Codex, Copilot, Kiro, or VS Code setup without needing the maintainer's harness layer.

---

## 4. Core Platform Capabilities

### 4.1 Five Portable Extension Primitives

| Primitive | Location in Module | How It Works Across Harnesses |
|---|---|---|
| **Skills & Commands** | `skills/<skill>/SKILL.md` | Agent Skills (`agentskills.io`) directory format. `user-invocable: true` exposes `/name` (Claude, dsh bridge, pi `skill-commands`) or `/skill:name` (stock pi). Supports portable `context: fork` for lightweight single-file subagents. Enforced by `bin/lint-skills.py`. |
| **Subagents** | `agents/<name>.md` | Claude-shaped agent personas (`name`, `description`, `tools`, optional `model`). Addressed uniformly as `<module>:<name>` via Claude's `Agent` tool or pi/dsh's `delegate_agent` bridge ([`agent-contract/`](../agent-contract/README.md)). Tool names are written in Claude spelling and translated per harness; unsupported tools drop with an informational warning. |
| **Lifecycle Hooks** | `hooks/hooks.json` | Claude-shaped `"type": "command"` hooks on `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, and `Stop` ([`hook-contract/`](../hook-contract/README.md)). Native on Claude; executed via foundation hook runners on pi and dsh with documented fidelity notes. |
| **Dynamic Workflows** | `workflows/<name>.workflow.js` | Structured multi-agent graphs (`agent()`, `parallel()`, `pipeline()`, `phase()`, `log()`, `args`) with a pure-literal `export const meta` ([`workflow-contract/`](../workflow-contract/README.md)). Native on Claude; dispatched as `<module>:<name>` via `run_workflow` on pi/dsh. Enforced by `bin/lint-workflows.py`. |
| **CLI Shims & MCP Servers** | `bin/<cmd>`, `mcp.json` | Executable `bin/` shims are appended to the agent Bash tool's `PATH` (after system entries) on Claude, pi, and dsh. MCP servers are declared once in Agent Plugins v1 `mcp.json`; Claude's `.mcp.json` is generated beside it. |

### 4.2 Multi-Harness Distribution & Selection

- **Claude Code:** Per-module plugins via `.claude-plugin/marketplace.json` and `.claude-plugin/plugin.json` (19 of 21 modules; `rea` and `simplify` intentionally omit Claude manifests to avoid built-in collisions or non-Claude transport constraints). Tracks `main` via `autoUpdate: true`.
- **pi:** Repo root `package.json` acts as a single pi package globbing `modules/*/skills/*` and explicitly excluding Claude-only modules (`!modules/<name>/**`). Consumed at pinned `vX.Y.Z` tags.
- **dsh:** Per-module installation via pnpm `path:` fragments (`github:allada-homelab/agent-harness-marketplace#vX.Y.Z&path:/modules/<module>`). Each module carries `dsh.bundle.patch` + an empty `cordis.patch.yml` so the foundation skills/hooks bridges discover it as a profile layer.
- **Agent Plugins v1 (`agent-plugins.org`):** Generated `modules/<name>/plugin.json` (and `mcp.json`) lets Cursor, Codex, Copilot, Kiro, and VS Code install modules directly.
- **Catalog & Filtering ([`modules/index.yaml`](../modules/index.yaml)):** Generated inventory listing every module's version, component kinds, target `harness:` list, and per-skill `tags:` / `command:` flags so downstream bootstraps can filter programmatically.

### 4.3 Quality Gates & Continuous Release Architecture

```mermaid
flowchart LR
    Dev["Author edits modules/&lt;name&gt;/"] --> Local["bin/check.sh<br/>(lints, manifest currency, tests, conformance)"]
    Local --> PR["Pull Request to main"]
    PR --> CI["GitHub Actions: check + smoke<br/>(real Claude validate, npm pi &amp; dsh)"]
    CI --> Merge["Merge to main"]
    Merge --> Tag["CI auto-cuts next vX.Y.Z tag<br/>(only if modules/ changed)"]
    Tag --> Bump["CI dispatches downstream fleet pin bump"]
    Merge -. "autoUpdate: true" .-> Claude["Claude Code"]
    Bump --> Fleet["Fleet manifest (pinned tags)"]
    Fleet --> PiDsh["pi &amp; dsh fleet"]
    Tag -. "Deployment seed job<br/>(currently hardcoded module subset)" .-> Hermes["Hermes Agent"]
    Merge -. "plugin.json (Agent Plugins v1)" .-> Other["Cursor / Codex / Copilot / VS Code"]
```

---

## 5. Module Portfolio (21 Modules)

The marketplace currently ships **21 modules** containing **46 skills**, **15 subagents**, **6 hook suites**, **8 CLI `bin/` bundles**, **1 workflow**, and **1 MCP server**.

### Pillar 1: Git Delivery, Orchestration & Multi-Session Coordination
| Module | Scope | Components | What It Delivers |
|---|---|---|---|
| **pr-flow** | Claude, pi, dsh | 1 skill, hooks, `bin/` | Branch + worktree lifecycle (`start`, `open`, `watch`, `sync`, `teardown`), CI watching, and protected-branch edit/commit hooks. |
| **switchboard** | Claude, pi, dsh | 1 skill, hooks, `bin/` | Concurrent-session coordination on one machine: active-session roster, messaging, shared-state ledger, and resource leases. |
| **software-factory** | Claude | 3 skills, hooks (+ UI `sidebar.tsx`), `bin/` | Unified PR dashboard & landing queue (`/prs`), autonomous ticket-to-PR orchestration (`/software-factory`), and natural-language settings. |
| **mega-run** | Claude | 1 skill, `bin/` | Unattended parallel subagent fan-out over a repo bounded by clock time or weekly usage budget. |
| **local-workers** | Claude | 1 skill, `bin/`, `mcp.json` | Explicit delegation to self-hosted models (`pi-run` coding agent + batched `decide` MCP tool). |

### Pillar 2: Code Quality, Review, Architecture & Standards
| Module | Scope | Components | What It Delivers |
|---|---|---|---|
| **best-practices** | Claude, pi, dsh | 13 skills | Domain rule libraries with stable citable IDs (containers, uv, Python, FastAPI, databases, repo hygiene, shell, Go, gRPC, QPKG, Claude Code, meta) + checklist-gated `/best-practices-audit`. |
| **best-practices-maintainer** | Claude | 1 skill, 1 workflow | Automated upstream-doc rule extraction, judging, and live-checking (`rules-sweep.workflow.js`). |
| **code-review** | Claude, pi, dsh | 1 skill, 3 agents | Size-gated PR review: 5-lens parallel fan-out, batch confidence scoring (drops `<80`), single `gh` comment. |
| **dual-agent-pr-review** | Claude | 2 skills, `bin/` | Parallel independent review from two user-selected AI reviewers reconciled into one evidence-backed consensus set. |
| **repo-sweep** | Claude, pi, dsh | 2 skills, 3 agents, `bin/` | Whole-repo read-only audit across 5 lenses with validated findings ledger across runs + optional fix PRs. |
| **simplify** | pi, dsh | 1 skill, 1 agent | 4-lens diff cleanup (reuse, simplification, efficiency, altitude) for harnesses without Claude's built-in `/simplify`. |
| **feature-dev** | Claude, pi, dsh | 1 skill, 3 agents | Harness-neutral port of Anthropic's 7-phase guided feature development (explore, clarify, architect, build, review). |
| **plan-for-dummies** | Claude, pi, dsh | 1 skill | Writes self-contained implementation specs executable by weaker/cheaper models or separate sessions. |

### Pillar 3: Real-Time Guardrails
| Module | Scope | Components | What It Delivers |
|---|---|---|---|
| **edit-lint** | Claude, pi\*, dsh | hooks only | Post-edit linter feedback (`shellcheck`, `actionlint`, `kubeconform`, `node --check`, `tsc`). |
| **sleep-guard** | Claude, pi\*, dsh | hooks only | Pre-tool blocker rejecting foreground `sleep >= 10s` or unbounded polling loops, naming better wait mechanisms. |

*\*`edit-lint` and `sleep-guard` run on pi via the hook runner, though `bin/render-index.py` currently omits `pi` from their `index.yaml` `harness:` list.*

### Pillar 4: Repo Knowledge, Observability & Self-Improvement
| Module | Scope | Components | What It Delivers |
|---|---|---|---|
| **okf-wiki** | Claude, pi, dsh | 6 skills, 4 agents, hooks | Per-repo Open Knowledge Format (`.wiki/`) memory: session-start digest, cheap background capture/re-verification, edit hints, and effectiveness reflection. |
| **agent-transcripts** | Claude, pi, dsh | 7 skills | Cross-harness transcript export (Claude, pi, dsh, and remote/Hermes ingestion), derived SQLite index, deterministic sweep, deep review, and lesson mining. |
| **plugin-tuneup** | Claude, pi, dsh | 1 skill, `bin/` | Iterative plugin/skill improvement driven by code inspection, real session transcripts, and user-journey analysis. |

### Pillar 5: Specialized Capabilities
| Module | Scope | Components | What It Delivers |
|---|---|---|---|
| **browser** | Claude, pi, dsh | 1 skill | Headless, hybrid (human login handoff), or debug-port browser automation on persistent per-identity profiles. |
| **artifacts** | Claude, pi, dsh | 1 skill | Self-contained local HTML artifact craft (dashboards, diagrams, dataviz) with stdlib check-and-deliver tooling. |
| **rea** | pi, dsh | 1 skill, 1 agent | Containerized Ghidra/native/bytecode reverse-engineering workflow via `ghcr.io/allada-homelab/rea`. |

---

## 6. Known Gaps & Strategic Roadmap Themes

From a product perspective, the marketplace has proven its "one tree, multiple harnesses" thesis—446+ PRs and 365+ tagged releases confirm high velocity. Three structural investments unlock the next stage of scale:

1. **Manifest Simplification (Reduce Authoring Tax):** Each module currently maintains 4 manifests (`package.json`, `.claude-plugin/plugin.json`, generated `plugin.json`, and an empty `cordis.patch.yml`) plus a root `.claude-plugin/marketplace.json` entry—requiring 3 manual file edits per version bump. Collapsing to a single source-of-truth manifest that generates the rest removes boilerplate and fixes metadata drift (`index.yaml` omitting `pi` on hook-only modules; `plugin.json` over-advertising harnesses).
2. **First-Class Hermes Support:** Hermes currently consumes the marketplace through a deployment seed job with a hardcoded module subset, without `bin/` on `PATH`, `hooks/hooks.json` execution, `delegate_agent`, or CI smoke coverage. Adding `hermes` to `HARNESSES`, driving the deployment seed job from [`modules/index.yaml`](../modules/index.yaml), putting seeded `bin/` on `PATH`, shipping a thin Hermes foundation plugin (hooks + agents), and adding `tests/smoke/hermes.sh` brings Hermes to parity with pi and dsh.
3. **Contract & Documentation Hygiene:** Bring [`hook-contract/README.md`](../hook-contract/README.md) and `bin/check.sh` up to date with newer Claude hook constructs already used in-tree (`if`, `async`, `Monitor`, `modules: ["./sidebar.tsx"]`), scope `local-workers/mcp.json` clearly as Claude-specific, and refresh [`README.md`](../README.md) (currently missing 10 of 21 modules).
