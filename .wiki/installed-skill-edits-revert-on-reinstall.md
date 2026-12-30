---
type: gotcha
title: Installed skill edits revert on reinstall — edit the marketplace source, not the installed copy
description: "An edit to an installed SKILL.md (pi's clone under ~/.pi/agent/git, Claude's plugin cache) is ephemeral: the next install re-creates it from modules/<m>/ in agent-harness-marketplace."
tags: [skills, modules, fleet]
generated: {by: okf-wiki/unknown, at: 2026-11-03T17:29:22Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-11-03T17:29:22Z, commit: c280ad7f53fc}
  - {by: okf-wiki/unknown, at: 2026-12-29T19:17:19Z, commit: 6ff24233f997}
  - {by: okf-wiki/unknown, at: 2026-12-29T20:13:30Z, commit: b31282a8c696}
sources:
  - {id: session-edit, resource: "dsh session 2026-11-03: edited installed rea SKILL.md 84→130 lines (Python-bytecode section), reported 'rea skill updated'"}
  - {id: installed-copy, resource: "diff 2026-11-03: ~/.dsh/profiles/web/node_modules/@allada-homelab/rea/skills/rea/SKILL.md is byte-identical to origin/main:modules/rea/skills/rea/SKILL.md (84 lines)"}
  - {id: claude-md, resource: "CLAUDE.md in agent-harness-marketplace: 'Pairing with the fleet' plus generated-manifest and version-bump rules"}
---

# Installed skill edits revert on reinstall — edit the marketplace source, not the installed copy

## Symptom

A dsh session edited `~/.dsh/profiles/web/node_modules/@allada-homelab/rea/skills/rea/SKILL.md` (84 → 130 lines, adding a Python-bytecode section) and reported "rea skill updated". Within two days the edit was gone: a plugin reinstall re-created the module from the marketplace repo at the pinned ref, and the installed file is byte-identical to origin/main's 84-line version.[^session-edit][^installed-copy]

## What fails

The same holds on pi and Claude Code: moving pi's package to another tag resets its clone to that tag, and Claude installs each version into its own cache folder. The case above happened on dsh, which is retired. Its installed copies under `~/.dsh/profiles/web/node_modules/@allada-homelab/<module>/` are generated artifacts, not sources: dsh installs each module at a git ref pinned by the fleet's `agents/modules.tsv` (CLAUDE.md → "Pairing with the fleet"), so the reinstall overwrites the whole directory with repo content at that ref.[^claude-md] An edit that never reaches the repo is silently reverted — no error, no merge, no warning. Tell: after a reinstall the installed SKILL.md is byte-identical to origin/main's; check with `diff <(git show origin/main:modules/<name>/skills/<skill>/SKILL.md) <installed-path>` — a stale installed copy means the repo was never updated.

## What works

Edit `modules/<name>/` in agent-harness-marketplace on a branch, bump `version` in its `plugin.json` (the changed-module version-bump rule, enforced by `CHECK_BASE=origin/main bin/check.sh`), regenerate the generated manifests with `uv run --script bin/render.py --write`, then run `CHECK_BASE=origin/main bin/check.sh`.[^claude-md] The fleet picks the change up only after the dotfiles pin bump (pairing case 2), which is the normal path.

## Why

The marketplace repo publishes from `modules/<name>/`; every other copy is a build product of the install step. The reinstall is the only writer of the installed tree, so a manual edit is at best a cache — and the agent's "rea skill updated" message refers to the installed file only.

## Verify

- `modules/rea/skills/rea/SKILL.md` :: `name: rea`
