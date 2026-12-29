# Primary User Journeys: `agent-harness-marketplace`

> **Scope:** Seven end-to-end journeys covering consumers (fleet, external, Hermes), authors (new modules, upstream ports), and maintainers (releases, retirements, transcript-driven continuous improvement). Grounded in `origin/main` (`f6f2fdd5`).

```mermaid
flowchart TD
    subgraph Consume ["Consume"]
        J1["J1: Daily Multi-Harness Workflow<br/>(Claude / pi / dsh)"]
        J2["J2: External User Install<br/>(Claude / pi / dsh / Agent Plugins v1)"]
        J6["J6: Hermes Agent Consumption<br/>(Current vs. Target)"]
    end
    subgraph Build ["Author &amp; Evolve"]
        J3["J3: Author New Module"]
        J4["J4: Port Official Claude Plugin"]
        J5["J5: Update, Auto-Release &amp; Retire"]
        J7["J7: Transcript-Driven Tuneup Loop"]
    end
    J1 --> J7
    J6 --> J7
    J7 --> J5
    J3 --> J5
    J4 --> J5
    J5 --> J1
    J5 --> J2
    J5 --> J6
```

---

## Journey 1: Daily Multi-Harness Developer Workflow (Fleet Consumer)

- **Persona:** Multi-Harness Fleet Operator working across Claude Code, pi, and dsh.
- **Trigger / Goal:** Deliver a code change safely and consistently without remembering which harness is active or losing safety rails/institutional memory.
- **Entry Point:** Starting a session in any repository on Claude Code, pi, or dsh.

### Flow
1. **Session bootstrap (automatic):**
   - `okf-wiki`'s `SessionStart` hook injects a digest of `.wiki/` concepts relevant to the repo.
   - `switchboard`'s `SessionStart` hook registers the session and surfaces peer sessions, recent posts, and active resource leases.
2. **Isolate work (`pr-flow`):**
   - User or agent runs `pr-flow start <slug>` (available as a bare command from `modules/pr-flow/bin/` on all three harnesses).
   - If the agent tries to edit or commit on `main`, `pr-flow`'s `protected-branch.py` hook blocks/warns it.
3. **Implement with live guardrails (`best-practices`, `edit-lint`, `sleep-guard`):**
   - Relevant `*-best-practices` skills trigger on file types/topics and supply citable rule IDs.
   - After every edit, `edit-lint`'s `PostToolUse` hook runs the matching linter (`shellcheck`, `actionlint`, `kubeconform`, `node --check`, `tsc`) and feeds findings back inline.
   - If the agent attempts a foreground `sleep 30` or unbounded poll, `sleep-guard`'s `PreToolUse` hook blocks it and points to the right wait primitive.
4. **Review, ship, and capture (`simplify` / `code-review` / `okf-wiki`):**
   - Agent runs `/simplify` (built-in on Claude; marketplace module on pi/dsh) or `/code-review` (dispatches 3–5 specialist subagents via `Agent` on Claude or `delegate_agent` on pi/dsh).
   - `pr-flow open` + `pr-flow watch` creates the PR and watches CI until green.
   - Non-obvious lessons are captured to `.wiki/` via `/capture` (`okf-wiki:scribe`).

### Outcome & Friction Points
- **Happy path:** Identical engineering workflow and guardrails regardless of whether the user opened Claude Code, pi, or dsh.
- **Known friction:**
  - Hook fidelity differs subtly by harness (e.g., `PreToolUse` rewrites become denies with suggested input on dsh; pi caps `Stop` blocks at 8).
  - Tool-name drop warnings appear on pi/dsh startup for Claude-only tools declared in `agents/*.md` (accepted by design).
  - Skills with `harness: [claude]` (`software-factory`, `dual-agent-pr-review`, `mega-run`, `local-workers`) are absent on pi/dsh.

---

## Journey 2: Installing a Module as an External Consumer

- **Persona:** External developer discovering `allada-homelab/agent-harness-marketplace` on GitHub.
- **Trigger / Goal:** Install one or more modules into their own agent harness without adopting the maintainer's harness layer.
- **Entry Point:** Reading [`README.md`](../README.md) or [`modules/index.yaml`](../modules/index.yaml).

### Flow
1. **Discovery:** User checks [`README.md`](../README.md) or [`modules/index.yaml`](../modules/index.yaml) to confirm which harnesses a module supports.
2. **Harness-specific install:**
   - **Claude Code:** Runs `/plugin marketplace add allada-homelab/agent-harness-marketplace` then `/plugin install <module>@agent-harness-marketplace` (or one-step `/plugin install <module> --marketplace allada-homelab/agent-harness-marketplace`). Skills, agents, hooks, `bin/`, and `.mcp.json` work natively out of the box.
   - **pi:** Runs `pi install git:github.com/allada-homelab/agent-harness-marketplace@vX.Y.Z` and optionally excludes unwanted modules in `settings.packages[].skills` (`!modules/<name>/**`) to save per-turn token budget.
   - **dsh:** Runs `dsh plugin --profile <p> add "github:allada-homelab/agent-harness-marketplace#vX.Y.Z&path:/modules/<module>"`.
   - **Agent Plugins v1 clients (Cursor, Codex, Copilot, Kiro, VS Code):** Points the client at `modules/<module>/` (which carries a spec-compliant `plugin.json` + `skills/` + optional `mcp.json`).
3. **First use:** User invokes `/name` (Claude) or `/skill:name` (pi) or lets the model auto-trigger on skill descriptions.

### Outcome & Friction Points
- **Happy path:** Claude Code and Agent Plugins v1 skill-only installs work with zero extra setup.
- **Known friction:**
  - **Self-hosted pi/dsh gap for external users:** Without a harness-side foundation layer (such as the maintainer's harness layer), stock pi runs skills as `/skill:name` without `hooks/hooks.json`, `delegate_agent`, `run_workflow`, or `bin/` on `PATH`; stock dsh installs the bundle inertly because it lacks the skills bridge and hook runner.
  - **Discovery lag:** [`README.md`](../README.md) currently lists only 11 of 21 modules, and generated `plugin.json` files advertise all harnesses even on Claude-only or hook-only (no-op) modules.

---

## Journey 3: Authoring & Shipping a New Cross-Harness Module

- **Persona:** Module Author / Maintainer.
- **Trigger / Goal:** Turn a recurring workflow, rule set, or guardrail into a versioned module available across harnesses.
- **Entry Point:** Reading [`.agents/skills/adding-a-module/SKILL.md`](../.agents/skills/adding-a-module/SKILL.md) and [`docs/authoring.md`](authoring.md).

### Flow
1. **Scaffold `modules/<name>/`:**
   - Author `skills/<skill>/SKILL.md` (directory form, `name == dirname`, description `<= 1024` chars, skill-relative `./` asset refs, no `CLAUDE_*` / `~/` / `` !`cmd` `` unless scoped `harness: [claude]`).
   - Optionally add `agents/*.md`, `hooks/hooks.json`, `workflows/*.workflow.js`, `bin/<shim>`, `mcp.json`, and `test/`.
2. **Author manifests:**
   - Write `package.json`, `.claude-plugin/plugin.json` (if Claude-enabled), empty `cordis.patch.yml`, and a `.claude-plugin/marketplace.json` entry — keeping `name`, `version`, and `description` aligned in all three places.
   - If every skill is scoped off pi, add `"!modules/<name>/**"` to root `package.json` `pi.skills`.
3. **Regenerate derived artifacts:**
   - Run `uv run --script bin/render-index.py --write` and `uv run --script bin/render-plugin-manifests.py --write` (updates [`modules/index.yaml`](../modules/index.yaml), `modules/<name>/plugin.json`, and `.mcp.json`).
4. **Verify locally:**
   - Run `CHECK_BASE=origin/main bin/check.sh` (runs lints, manifest currency, version agreement, private-path grep, `claude plugin validate`, conformance tests, Python/Node tests, and advisory `bin/fleet-pairing.sh`).
   - Commit updated `pnpm-lock.yaml` if workspace dependencies changed.
5. **Open PR & ship:**
   - CI runs `check` + `smoke` (real npm `pi` and `dsh`).
   - On merge to `main`, CI automatically cuts the next `vX.Y.Z` patch tag and dispatches the downstream fleet pin-bump workflow.
6. **Pair with the fleet:**
   - Add a row for `<name>` in the downstream fleet manifest (and, if Hermes-compatible, include `<name>` in the Hermes deployment seed job's module list).

### Outcome & Friction Points
- **Happy path:** Strong CI guardrails catch portability breaks before merge; tagging and fleet pin bumps happen automatically once registered.
- **Known friction:**
  - High manifest ceremony (3 hand-edited manifests + empty `cordis.patch.yml` + 2 generated files + root `pi.skills` exclusion).
  - Adding a new module still requires manual registration in downstream deployment repositories (the fleet manifest, plus the Hermes deployment seed job).

---

## Journey 4: Porting an Upstream Claude Code Plugin

- **Persona:** Module Author / Maintainer.
- **Trigger / Goal:** Bring a high-value plugin from `anthropics/claude-plugins-official` (or a third-party Claude marketplace) to all harnesses without locking into Claude-only idioms.
- **Entry Point:** Sparse-checking out the upstream plugin and following the translation table in [`.agents/skills/adding-a-module/SKILL.md`](../.agents/skills/adding-a-module/SKILL.md) (modeled on `modules/code-review` and `modules/feature-dev`).

### Flow
1. **Audit upstream source:** Read actual plugin files (`.claude-plugin/plugin.json`, `commands/`, `agents/`, `skills/`, `hooks/`, `LICENSE`) rather than trusting upstream's README.
2. **Translate to harness-neutral form:**
   - Convert `commands/<x>.md` → `skills/<x>/SKILL.md` (`user-invocable: true` + `argument-hint`).
   - Drop `model:` pins on agents (standing model-agnostic decision); move inline "use a Haiku/Sonnet agent" prose into explicit `agents/<role>.md` files.
   - Replace `allowed-tools:` on non-forked skills with prose discipline; generalize `CLAUDE.md` → `CLAUDE.md` and `AGENTS.md`; strip Anthropic-specific house style; neutralize "Claude" in user-facing output.
   - Resolve built-in name collisions (either rename the skill after the module, or scope off Claude like `modules/simplify`).
   - Document upstream source, license, deviations, and unchanged rubrics in the module README's **Provenance** section.
3. **Verify & ship:** Follow Journey 3 steps 3–5.
4. **Prevent double registration in fleet:** Disable `<name>@claude-plugins-official` in the fleet's Claude Code settings (`bin/fleet-pairing.sh` warns when paired config is present locally and the upstream plugin is still enabled).

### Outcome & Friction Points
- **Happy path:** One clean, auditable port runs everywhere and preserves a diffable provenance baseline for future upstream re-syncs.
- **Known friction:** Every agent-dispatching port currently has to hand-write a 4-way dispatch block (Claude `Agent`, pi/dsh `delegate_agent`, Hermes `delegate_task`, inline fallback).

---

## Journey 5: Updating, Auto-Releasing, or Retiring a Module (Maintainer Operations)

- **Persona:** Marketplace Maintainer.
- **Trigger / Goal:** Ship a bug fix/enhancement to every machine cleanly, or remove a deprecated module without wedging automated pin bumps.
- **Entry Point:** A PR modifying or deleting a directory under `modules/`.

### Flow A — Routine Update
1. Edit module code/skills/tests and bump its version in `package.json`, `.claude-plugin/plugin.json`, and `.claude-plugin/marketplace.json`.
2. Re-run `render-index.py --write` and `render-plugin-manifests.py --write` (stale `plugin.json` or `index.yaml` fails CI).
3. Merge PR after `check` (with `CHECK_BASE=origin/main` enforcing the version bump) and `smoke` pass.
4. CI's `tag` job cuts `vX.Y.(Z+1)` and CI's `fleet-bump` job dispatches the downstream fleet pin-bump workflow, which opens and auto-merges the pin update once its tests pass.
5. **Rollout:** Claude Code auto-updates on its next marketplace refresh; pi and dsh pick up the new tag on the next fleet sync; Hermes picks up the newest `v*` tag on the next container/pod restart via its deployment seed job.

### Flow B — Retiring a Module
1. Delete `modules/<name>/` (ensuring no leftover `node_modules/` directory remains), remove its `.claude-plugin/marketplace.json` entry and any root `pi.skills` exclude, and regenerate [`modules/index.yaml`](../modules/index.yaml).
2. Merge PR (cuts a new tag without the module).
3. Remove the module from the downstream fleet manifest (and from the Hermes deployment seed job if listed). Until removed from the fleet manifest, automated pin bumps refuse to merge.

### Outcome & Friction Points
- **Happy path:** Routine skill/script fixes reach the entire Claude/pi/dsh fleet with zero manual follow-up after merge.
- **Known friction:**
  - Two independent version numbers exist (per-module semver vs. repo-wide `vX.Y.Z` tag), and forgetting any one of the 3+1 per-module version files fails the gate.
  - Hermes only refreshes when its deployment seed job runs (e.g., on container/pod restart), not on tag dispatch.

---

## Journey 6: Running Marketplace Modules on Hermes (Current vs. Target State)

- **Persona:** Infrastructure Operator & Autonomous Hermes Agent (running in a containerized/remote execution environment).
- **Trigger / Goal:** Give Hermes the same skills, CLIs, subagents, and safety hooks that Claude/pi/dsh use, without maintaining duplicate vendored copies in deployment repositories.
- **Entry Point:** A Hermes deployment seed job (e.g., init container fetching a tagged archive) + Hermes config pointing `skills.external_dirs` at the seeded directory.

### Current Flow (As-Is)
1. At startup, the deployment seed job resolves the newest `v*` tag in `agent-harness-marketplace` and extracts `skills/`, `agents/`, and `bin/` for a **hardcoded module subset** into `<hermes-skills>/marketplace/<module>/`.
2. Hermes discovers all `SKILL.md` files via `skills.external_dirs: ["<hermes-skills>"]`.
3. **Runtime workarounds kick in:**
   - **CLIs (`bin/`):** Not on `PATH`. Skills either include Hermes-specific relative-path instructions (e.g., `./../../bin/switchboard`) or rely on environment-specific script overrides.
   - **Subagents (`agents/*.md`):** No `delegate_agent` tool. Six skills carry copy-pasted Hermes prose instructing `delegate_task` to inline `./../../agents/<name>.md`; `rea` currently lacks it.
   - **Hooks (`hooks/hooks.json`):** Never run. Equivalent guardrails (such as `sleep-guard`) have to be hand-vendored into Hermes's own hook config, while `edit-lint`, `pr-flow` branch guards, `okf-wiki` hooks, and `switchboard` hooks do not fire.
   - **Verification:** No Hermes check exists in `agent-harness-marketplace` CI.

### Target Flow (To-Be)
1. `hermes` is a first-class entry in `HARNESSES` (`bin/lint-skills.py`, [`modules/index.yaml`](../modules/index.yaml)).
2. The deployment seed job reads [`modules/index.yaml`](../modules/index.yaml) at the pinned tag and extracts every `hermes`-eligible module (`skills/`, `agents/`, `bin/`, `hooks/`)—removing the hardcoded module list.
3. Hermes's execution environment appends `<hermes-skills>/marketplace/*/bin` to `PATH`.
4. A thin Hermes foundation plugin (`register(ctx)`) executes `hooks/hooks.json` (retiring vendored guardrail copies) and exposes `delegate_agent` over `agents/*.md` (retiring per-skill Hermes fallback boilerplate).
5. CI runs `tests/smoke/hermes.sh` alongside `pi.sh` and `dsh.sh` to verify every `hermes`-scoped skill loads cleanly on every PR.

---

## Journey 7: Closed-Loop Self-Improvement (`agent-transcripts` → `plugin-tuneup`)

- **Persona:** Fleet Operator / Plugin Maintainer.
- **Trigger / Goal:** Continuously improve marketplace modules based on how agents *actually* use them in real sessions—rather than guessing.
- **Entry Point:** Periodic `agent-transcripts` ingestion (covering Claude Code, pi, dsh, and remote/Hermes sessions) + `/plugin-tuneup <module>`.

### Flow
1. **Observe:** Sessions from all harnesses are exported to the on-device cache and indexed into SQLite (`transcript-ingest`).
2. **Detect friction:** `transcript-sweep` flags tool errors, retry loops, and oversized outputs; `/plugin-tuneup` combines code inspection, transcript evidence, and user-journey checks to propose concrete fixes or additions.
3. **Decide & deliver:** The user approves specific recommendations; the agent implements them in a `pr-flow` worktree on `agent-harness-marketplace`, verifies with `bin/check.sh`, and ships via Journey 5.
4. **Compound:** `plugin-tuneup` records prior findings and decisions so subsequent runs build on history instead of re-proposing rejected ideas.

### Outcome & Success Signal
- Modules evolve directly from production agent behavior across all four harnesses, closing the loop between daily usage (Journeys 1 & 6) and module authoring (Journeys 3 & 5).
