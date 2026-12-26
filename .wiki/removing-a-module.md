---
type: runbook
title: Removing a module
description: Deleting modules/<name> — take it off Hermes' seed list first, then sweep refs the gate misses (pi exclude, smoke tests, lockfile importer); dated records get a note, not a rewrite.
tags: [modules, removal, check-sh, pi, smoke, fleet]
generated: {by: okf-wiki/unknown, at: 2026-12-26T15:57:16Z}
verified:
  - {by: okf-wiki/haiku, at: 2026-10-10T03:34:45Z, commit: 41c5f19df087}
  - {by: okf-wiki/deepseek, at: 2026-10-25T07:05:14Z, commit: 2596aa106bc7}
  - {by: okf-wiki/haiku, at: 2026-11-04T15:40:04Z, commit: 02f90b24e011}
  - {by: okf-wiki/unknown, at: 2026-12-26T15:57:05Z, commit: 0587a7430639}
  - {by: okf-wiki/unknown, at: 2026-12-26T15:57:16Z, commit: 0587a7430639}
sources:
  - {id: s1, resource: commit:002649c, title: Remove five modules and the references that outlived them}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/36, title: "PR #36"}
  - {id: s3, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/41, title: "PR #41 fleet pairing: a removed module loses its row"}
  - {id: s4, resource: bin/check.sh, title: root pi manifest check iterates existing modules only}
  - {id: s5, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/156, title: "PR #156 removing modules/code-simplifier; commit 02f90b2; pnpm v11.22.0"}
  - {id: s6, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/426, title: "PR #426 Remove the ste-writing module (Hermes list before the tag; dotfiles row)"}
  - {id: s7, resource: homelab kubernetes/apps/hermes-agent/resources/deployment.yaml (seed-skills init container), title: Hermes seed loop}
---

# Removing a module

## When

Retiring any `modules/<name>/`. The `adding-a-module` skill covers only the add
direction, and `bin/check.sh` checks existing modules, so leftovers of a deleted
one mostly pass the gate silently.[^s1][^s2]

## Steps

1. Hermes first. Grep the homelab `seed-skills` loop for `<name>`. If listed, its removal
   is a homelab PR, merged **and** rolled out (new Hermes pod running) before the marketplace
   PR merges: that merge cuts the `v*` tag the next pod start reads.[^s6][^s7] Once the tag
   lacks the module, `git archive` exports the whole repo with exit 0 (observed 2026-12-26:
   86 `SKILL.md` files while listed, 37 once off). See
   [hermes-seeds-skills-agents-only](./hermes-seeds-skills-agents-only.md).
2. `git rm -r modules/<name>`, then delete any untracked `modules/<name>/node_modules/`
   left behind — a leftover directory makes `check.sh` treat it as a module with no
   `package.json`.
3. Remove its entry from `.claude-plugin/marketplace.json` (the gate does flag an
   orphan entry).
4. Remove `"!modules/<name>/**"` from the root `package.json` `pi.skills` if present.
   **The gate does not flag this one**: the pi-manifest step loops over existing
   module directories, so an exclude for a vanished module passes forever.[^s4]
5. Regenerate: `uv run --script bin/render-index.py --write` and
   `uv run --script bin/render-plugin-manifests.py --write`; run `pnpm install` so the
   module's importer leaves `pnpm-lock.yaml`, and commit that. Under pnpm 11 a plain
   `pnpm install` (even with `--fix-lockfile`, or after deleting `pnpm-lock.yaml`) keeps
   the dead `modules/<name>: {}` importer: pnpm rebuilds the lockfile from its internal
   copy `node_modules/.pnpm/lock.yaml`. Move that file aside, then `pnpm install` prunes
   the importer and `pnpm install --frozen-lockfile` passes. The gate does not catch it.[^s5]
6. `grep -rn '<name>'` outside `modules/`: repoint `tests/smoke/pi.sh` and
   `tests/smoke/dsh.sh` at a surviving module — the smoke job runs only in CI, never
   in `check.sh`, so a dangling smoke reference fails only after you push. Fix README
   and live docs.
7. Dated records — `docs/superpowers/specs/*`, `docs/superpowers/plans/*`, `handoff.md`
   — describe the repo as of their date: add a `> **Historical record — do not update.**`
   note naming what changed instead of rewriting them. The `docs/install-*.md`
   walkthroughs record real command output, so re-run them against the current CLIs
   rather than editing the output by hand.[^s1]
8. Fleet pairing case 4: the paired dotfiles change deletes the module's
   `modules.tsv` row (no tombstones since 2026-09-16); name it in the PR body.[^s3]
   That row removal lands before the marketplace PR too: the pin bump refuses to merge
   while a row names a missing module (`CLAUDE.md`, fleet pairing case 4).

## Check it worked

- `CHECK_BASE=origin/main bin/check.sh` → `ALL CHECKS PASSED`; `bin/fleet-pairing.sh`
  warns `points at a module this checkout no longer has` until the dotfiles row goes.
- `grep -n 'modules/<name>:' pnpm-lock.yaml` prints nothing; the gate passes a stale importer.
- `grep -rn '<name>' --exclude-dir=node_modules .` hits only the historical records.
- The PR's `smoke` job is green.

## Verify

- `bin/check.sh` :: `for mod in sorted(p for p in pathlib.Path("modules").iterdir() if p.is_dir()):`
- `bin/check.sh` :: `excluded = f"!modules/{mod.name}/**" in skills`
- `bin/fleet-pairing.sh` :: `points at a module this checkout no longer has`
- `handoff.md` :: `Historical record — do not update.`
- `pnpm-workspace.yaml` :: `modules/*`
