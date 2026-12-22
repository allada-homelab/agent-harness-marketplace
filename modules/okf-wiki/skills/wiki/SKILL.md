---
name: wiki
description: The contract for this repo's agent wiki at .wiki/ (Open Knowledge Format v0.3) — what belongs in it, the six concept types and their templates, the frontmatter and Verify-anchor rules, the okf.py script that does every deterministic step, and the receipt lines. Read it before writing, moving or judging any .wiki/ file; the capture, recall, ingest, tend and reflect skills build on it.
user-invocable: false
---

# okf-wiki: the contract

Not running as Claude (pi, dsh or another open-weights model)? Also read `./open-models.md` now and
follow it; where it is stricter than this file, it wins.

`.wiki/` at the repository root is a small knowledge bundle for agents. Each concept is one
markdown file with YAML frontmatter. The point is knowledge the code cannot tell you: why a
thing is the way it is, what breaks and how, how to operate it. A good wiki makes the next
agent faster and keeps it from repeating a mistake.

## The capture bar

Write a concept only when **all** hold:

1. **Not recoverable by grepping the code.** File maps, signatures and restated docs fail —
   including a fact already written in the repo's `docs/` (decision logs, tickets, plans,
   runbooks), a skill, a README, CHANGELOG or a comment or docstring beside the code the next
   agent would edit. "The doc states the conclusion but not the reason" does not save a
   concept when any repo file holds the reason. Fix that text instead of copying it.
2. **Durable.** It will still be true next month, or it records a decision with its reason.
3. **Actionable.** Its description can change what the next agent does.
4. **Not already always loaded.** `CLAUDE.md`, `AGENTS.md` and other files a harness injects
   every session are in context already; a wiki copy costs tokens twice and drifts. Leave
   such rules there.

Good: a runtime failure mode and its cause, a rejected alternative and why, a deploy step
that is easy to get wrong, a convention the linter cannot enforce, an external system's
quirk. Bad: "the auth module lives in src/auth", a summary of a README, a changelog entry.

## Types and templates

Exactly one of `gotcha`, `decision`, `runbook`, `convention`, `architecture`, `reference`.
Body sections per type (the script scaffolds them):

| Type | Sections |
|---|---|
| gotcha | Symptom · What fails · What works · Why |
| decision | Decision · Why · Rejected alternatives · Revisit when |
| runbook | When · Steps · Check it worked |
| convention | Rule · Why · Example |
| architecture | Shape · Why this way · Boundaries |
| reference | What · Where · Caveats |

Every concept ends with `## Verify`. Keep the body under about 400 words.

## Frontmatter

```yaml
---
type: gotcha
title: pnpm drops peer deps of workspace-linked modules
description: pnpm install warns of unmet peers in workspace-linked modules; add them to the root package.json, because hoisting skips links.
tags: [pnpm, deps]
generated: {by: okf-wiki/haiku, at: 2026-09-25T16:40:00Z}
verified:
  - {by: okf-wiki/haiku, at: 2026-09-25T16:40:00Z, commit: 527c417aa1b2}
sources:
  - {id: s1, resource: "commit:e4132f6", title: fix peer deps}
---
```

- `description` is the retrieval signal: one sentence, at most 200 characters. Start it with
  the trigger the next agent will see or search for (the tool, command or error text), then
  the claim and its reason, as in the example above. Agents often act on the description alone.
- **Never type `generated` or `verified` yourself.** `okf.py stamp` writes them with the real
  time and commit.
- `human:<id>` appears in `verified` only after the user explicitly confirmed the concept.
- `tags` are lowercase-kebab topics that link a concept to its neighbours. Run `okf.py tags`
  first and reuse an existing tag over coining a variant; never tag the concept's type or the
  repository's name, which every concept here shares.
- `triggers` (optional) names the call a concept matters at, so a hook shows its id and
  description to the agent at that call, once per session: `commands` is literal text found
  as whole words in a Bash command, `paths` is globs over the repo-relative path a Read, Edit
  or Write touches (`*` also crosses `/`; quote a glob that starts with `*`):
  `triggers: {commands: [lmcache, docker compose up], paths: [deploy/gpu/**]}`. Add them
  when acting without the concept costs a failed run (a runbook step, a command a gotcha
  predicts will fail), and keep them specific: `git` would fire on every session. They
  show on Claude Code and pi; dsh drops PreToolUse context.
- Cite claims with footnotes `[^s1]` that match a `sources[].id`. A source is a repo path, a
  `commit:<sha>`, a full PR or issue URL, or a short description of where it came from.
- Link other concepts with relative links, `[<how it relates>](./<id>.md)`, and let the link
  text say how they relate ("the cache it depends on", not "see here").
- Never write credentials, tokens or keys, not even as examples. Use `<placeholder>`.
- To retire a concept, set `status: deprecated`, say why in the body, and when another concept
  replaces it set `superseded_by: ./<id>.md`. `mv` rewrites links and `superseded_by` alike.
- A `.md` file in `.wiki/` without a `type` (a README, say) is not a concept: `okf.py` skips
  it and `validate` warns.

## Verify anchors

Grep-only checks the script evaluates; nothing in a concept is ever executed.

```
- `pkg/foo.py` :: `resolve_peers`        # the file contains this literal text
- `pnpm-workspace.yaml` :: /hoist/ => 0  # the regex matches exactly N times
- none: external vendor behaviour         # no code anchor exists; say why
```

Anchor the files whose change would make the concept wrong. Paths are repo-relative. Never
use line numbers.

## okf.py

`./okf.py` beside this file (resolve it against this skill's directory, not the repo). Run it
with `python3` (passing `--root <path>` before the verb when targeting another checkout) from
anywhere inside the repository. The last line is always `okf: <verb> <verdict> [detail]`; act on it.

| Verb | Use |
|---|---|
| `new <type> <slug> [--title T] [--check] [--force]` | scaffold a concept; `--check` tests availability without writing; exit 3 lists near-duplicates to update instead (`--force` only when they truly differ) |
| `stamp <id> [--by <actor>] [--generated] [--verified] [--human-confirmed]` | after a content change pass both; after a re-check pass `--verified`; `--human-confirmed` is required with `human:<id>`; it refuses while anchors fail. A check older than the last `--generated` no longer counts (OKF v0.3 §5.3), so `--generated` alone leaves the concept UNVERIFIED |
| `validate [ids]` | conformance; fix every ERROR |
| `anchor <id>` | evaluate the Verify anchors |
| `dupcheck [--anchor <path>] <term>...` | read-only: grep the anchor file (with the three lines above each hit), docs, other concepts, tests and CI config for terms a proposed concept would state; run it before proposing or verifying one |
| `fresh [ids]` | FRESH / TOUCHED / STALE / UNANCHORED / UNVERIFIED from git: TOUCHED means an anchor file changed but the anchors still pass (not ⚠); STALE (⚠) means an anchor failed or its matched text changed |
| `todo` | one line per current (not deprecated) concept needing work (`ERROR <id>: ...`, STALE, UNVERIFIED, UNANCHORED) then `okf: todo none` or `okf: todo <n> concepts`; exit 0; TOUCHED and WARN are not work |
| `mv <old> <new>` | rename and rewrite every inbound link |
| `tags [tag...] [--suggest]` | every tag by use count; with tags, the concepts carrying each; `--suggest` lists spelling and plural variants to merge, redundant and malformed tags |
| `retag <old> <new>`, `retag <old> --drop` | rename or merge a tag across every concept, or remove it |
| `index`, `digest` | rebuild `index.md`, print the session digest (hooks do both) |
| `migrate <dir> [--dry-run]` | import another OKF or llm-wiki bundle |
| `migrate --anchors-from-legacy [--dry-run]` | turn a migrated concept's Legacy verification grep/path lines into anchors that pass; idempotent |
| `fanout [--fanout N]` | parallel width: flag, else `OKF_WIKI_FANOUT`, else 4 |
| `stats [--days N] [--mark]` | effectiveness counts for the reflect skill (`--days` defaults to 60); act on `transcripts.read`/`never_cited` only when `transcripts.capabilities.reads` is true |

Never edit `.wiki/index.md` by hand; `new`, `stamp`, `mv` and the hooks rebuild it, and
`validate` fails a stale one (fix: `okf.py index`). There is no `log.md`: history is
`git log -- .wiki/`.

## Receipts

After any wiki change, print exactly one line per concept so the user can see and revert it:

- `wiki: +<type>/<id>` created or updated
- `wiki: ~healed/<id>` re-verified or fixed after going stale
- `wiki: -deprecated/<id>` retired
- `wiki: #<old> -> <new> (N concepts)` or `wiki: #<old> dropped (N concepts)` a tag
  retagged across the bundle; one line per `retag`, not per concept
- `wiki: ✗ <id> — <reason>` a write that failed or was rejected
- add ` (inline)` when you did the scribe's work yourself because no agent tool was available

## Dispatching the okf-wiki agents

The agents are `okf-wiki:scribe`, `okf-wiki:explorer`, `okf-wiki:auditor` and
`okf-wiki:lander`. On Claude Code use the Agent tool with that
`subagent_type`, in the background for the scribe and the lander. On pi and dsh use
`delegate_agent` with that `agent_type`; on dsh also pass `run_in_background: true` for the
scribe and the lander. On `pi` subagents run synchronously with a timeout, so avoid dispatching
a 1-hour blocking `lander` child there (run `pr-flow` watch directly or skip background
`lander`). On Hermes, `delegate_task` has no agent types: one `tasks` entry per
agent, `goal` is the brief, `context` is the body of `../../agents/<name>.md` (scribe and
lander in the background). Scribe briefs must include the absolute path of `okf.py`. If no
agent tool exists, follow the agent's steps yourself from `../../agents/<name>.md`.

**Stall rule.** A backgrounded scribe takes roughly 2–5 minutes, and cold starts or
history-reading explorers can take minutes with nothing on disk. A `.wiki/<id>.md` with an
unfilled `<fill:` placeholder means its scribe is still writing, not stalled — the Stop hook
already stays quiet about it rather than nudging you to commit it. Never interrupt, revert,
re-dispatch or hand-finish an agent based on on-disk state before about 30 minutes of
wall-clock time since dispatch, and not even then without evidence of no progress (no receipt,
and for a scribe its `.wiki/<id>.md` absent or with an mtime unchanged for that whole stretch).
Past that bar, stop that one agent first before redoing its work (a new agent, or inline with
` (inline)`), so two writers never share a file.

The scribe's "only `.wiki/`" limit is an instruction, not a sandbox (a plugin agent cannot
carry its own hooks or permission mode), so check it before you commit. Run
`git -C <root> status --porcelain` before dispatching and again after the last receipt. Any
path outside `.wiki/` that appears or changes between the two came from a scribe: name it to
the user, and don't commit or revert it yourself. Commit `.wiki/` paths only.
