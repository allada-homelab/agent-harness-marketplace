# agent-harness-marketplace

One content tree, three harnesses. Every module under `modules/<name>/` installs
natively on Claude Code, pi and dsh from the same directory. The shared content is
Agent Skills (`skills/<skill>/SKILL.md`); each harness reads its own thin manifest
beside them. This repo ships user-facing modules only — the harness-side
foundation lives in the maintainer's dotfiles layer.

## Before changing anything under `modules/`

Read the `adding-a-module` skill (`.agents/skills/adding-a-module/SKILL.md`). It
has the procedure, the manifests that must agree, and the traps. `docs/authoring.md`
has the portable `SKILL.md` contract. Do not reconstruct either from memory.

## Constraints that bite

- **`modules/<name>/plugin.json` is the only manifest you edit**, and in it only
  `version`, `description`, `license` and our `extensions` block (`harnesses`, plus
  `claude` for Claude-only keys such as `userConfig`). `uv run --script
  bin/render.py --write` fills in the rest of that file and generates every other
  one: `.claude-plugin/plugin.json`, `.mcp.json`, `package.json`,
  `.claude-plugin/marketplace.json`, the root `package.json` `pi.skills`,
  `modules/index.yaml` and the README's module table.
- **Agent Plugins stays at 1.0.0.** Hermes refuses a manifest that names 1.1.0
  (`.wiki/hermes-loads-only-agent-plugins-1-0-0.md`).
- **A changed module must bump its `version`** — pi and dsh install at a tag, so an
  unbumped change is invisible to them.
- **A content module's `cordis.patch.yml` must be empty.** Older modules carried
  loader rows; copying one now fails the gate.
- **`extensions/` and `lib/` are forbidden** by `tests/conformance/`. Those are
  harness *plugin* code loaded inside the pi or dsh process; reintroducing them is
  a repo-shape decision — stop and ask. Scripts a skill runs, and a module `bin/`,
  are not that and are fine.
- **A module may ship commands in `bin/`, and every harness puts them on PATH.**
  Claude Code, pi and dsh all add each enabled module's `bin/` to the bash tool's
  PATH (pi and dsh through the maintainer's dotfiles harness layer), appended
  after the user's own entries, so a module command can never shadow `git` or
  another system command. Use it when a skill drives a CLI: the skill then says
  `pr-flow open` instead of a skill-relative `python3 …/pr-flow.py`. Keep each
  entry a thin, executable shim that runs with what every host has (`sh`,
  `python3`, `uv run --script`) — not a compiled per-platform binary — and give
  it a name unlikely to collide with another module's, since a clash resolves by
  load order. `modules/pr-flow/bin/pr-flow` is the reference example. One cost:
  claude.ai and Cowork refuse to install a plugin with a top-level `bin/`, so a
  module that must install there keeps its scripts out of `bin/`.
- **Skills are portable by default.** No `allowed-tools`, `model`, `CLAUDE_*`
  placeholders, absolute or `~/` paths, or bang-backtick shell injection unless
  the skill is scoped `harness: [claude]` — and that unlocks them only when the
  scope is *exactly* `[claude]`. Claude Code's loader executes a bang-backtick
  sequence at load time even inside a code span, so never write one in any body.
- **Agent `tools:` (and a forked skill's `allowed-tools:`) is written in Claude's
  tool names and translated per harness — a name a harness does not have is
  dropped with one warning line, by design, and never an error.** This is the
  documented `agent-contract` behavior. Our standing decision is to keep the
  full tool list and embrace the drop-with-a-warning rather than trim to the
  intersection that exists on every harness: the dropped names are informational
  (pi runs and exits 0; dsh omits `toolFilter`), the read-only capability the
  agent actually uses is unaffected, and it lets one file declare harness-
  specific tool spellings (e.g. `read-image` and `ReadImage`) so each harness
  uses the name it knows. Do not trim a `tools:` list purely to silence the
  startup warning.
- **No private paths** — no absolute paths, homelab hostnames or RFC1918
  addresses anywhere under `modules/`, `docs/` or `README.md`. There is a grep.

## Verify before claiming done

```
bin/check.sh                          # the deterministic gate; CI runs exactly this
CHECK_BASE=origin/main bin/check.sh   # + the changed-module version-bump rule
bin/check.sh --no-node                # same minus the pnpm/node suites
```

`bin/check.sh` is not all of CI: the `smoke` job (real pi and dsh installed from
npm, `tests/smoke/`) runs separately and `check.sh` never invokes it. Capture the
baseline first — a failure in a module you did not touch is not yours to fix, but
say so rather than reporting a green gate.

## Pairing with the fleet

This repo publishes; it installs nothing. The maintainer's dotfiles repo
(`.davidallada-developer-setup`, private) consumes it through one file,
`agents/modules.tsv` — a row per module pinning this repo at a **tag** and
switching it on or off per harness — rendered by `render-modules.py` into
`claude/settings.json`, `pi/settings.json` and every dsh profile. pi and dsh get a
change only after the paired dotfiles change; Claude Code follows this repo's `main`
and takes a module's new version at its next plugin refresh. Six cases need one:

1. **New module** → a `modules.tsv` row, or the fleet never installs it.
2. **Any merge under `modules/`** → it cuts a tag, and CI's `fleet-bump` job
   dispatches the dotfiles `modules-update` workflow, which opens the pin bump
   and merges it once its tests pass. Nothing to do by hand. If the pin lags
   the newest tag, read that workflow's last run log. A run without the
   `DOTFILES_DISPATCH_TOKEN` secret fails red, and the daily cron picks up the bump.
3. **A port of an official Claude plugin** → disable `<name>@claude-plugins-official`
   in the fleet's `claude/settings.json`, or Claude registers the skill twice.
4. **Removed module** → delete its row (decided 2026-09-16). Accepted cost: pi
   loses the `!modules/<m>/**` exclude, so a failed ref move can expose the
   old clone's copy until the move succeeds, and the renderer retracts the
   Claude key only while another row for the marketplace survives. Until the
   row goes, the automatic pin bump refuses to merge.
5. **A contract change** (`agent-contract/`, `hook-contract/`,
   `workflow-contract/`, the `mcp.json` rules) → the executable corpus and the
   bridges live in dotfiles `agents/*-contract/`; land there first, then here.
6. **A skill that needs a bridge feature that does not exist yet** (a new tool
   mapping, dispatch shape, event) → a bridge change in dotfiles before the
   module may rely on it.

Skill bodies, docs, generated manifests, tests and lone version bumps need no
pairing; they ride the next pin bump. `bin/check.sh` runs
`bin/fleet-pairing.sh`, which reads the dotfiles declaration when it is on this
machine and **warns** (never fails) on cases 1–4. Every handoff that touches
`modules/` or a contract names the paired dotfiles change it needs, or says none.

## Repo-scoped agent resources

Project skills live in `.agents/skills/<name>/SKILL.md` so all three harnesses
read them; `.claude/skills` is a relative symlink onto that directory. Do not add
`.claude/commands/` (Claude would register the command twice) or an `AGENTS.md`
beside this file (dsh loads both and injects the text twice).
