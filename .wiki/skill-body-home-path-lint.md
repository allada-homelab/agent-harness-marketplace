---
type: gotcha
title: "SKILL.md body ~/ path: lint-skills.py fails it, rules.py lint passes it"
description: "lint-skills.py: absolute path '~/x' in a SKILL.md body fails CI, though tools/rules.py lint passes; run bin/lint-skills.py after editing a SKILL.md, since neither checks rule files."
tags: [skills, check-sh]
generated: {by: okf-wiki/unknown, at: 2026-11-30T14:39:45Z}
verified:
  - {by: okf-wiki/claude-haiku-5-5, at: 2026-11-02T16:44:32Z, commit: 40d5afd2af87}
  - {by: okf-wiki/unknown, at: 2026-11-30T14:39:45Z, commit: 582b8f3bf478}
sources:
  - {id: pr146, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/146}
  - {id: pr218, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/218}
  - {id: fix-ba6bbd0, resource: "commit ba6bbd0 in agent-harness-marketplace: writes 'the per-user .qdkrc' instead of ~/.qdkrc"}
---

# SKILL.md body ~/ path: lint-skills.py fails it, rules.py lint passes it

## Symptom

PR 146 passed the best-practices library lint locally (then `tools/lint.sh`, since replaced by `tools/rules.py lint`), then its first CI run failed with `FAIL modules/best-practices/skills/qpkg-best-practices/SKILL.md: absolute path '~/.qdkrc' in body; reference assets skill-relative`.[^pr146]

## What fails

A home-relative `~/` path anywhere in a `SKILL.md` body fails `bin/lint-skills.py`, even inside a backtick code span. The regex is `ABS_PATH` at `bin/lint-skills.py:51`; `/home`, `/Users`, `/usr`, `/opt` and `/etc` paths match it too. The check is skipped for `claude`-scoped skills.

## What works

The same `~/.qdkrc` text in a rule file under `references/` was not flagged, because the check covers `SKILL.md` bodies only. The fix was to write "the per-user `.qdkrc`".[^fix-ba6bbd0]

## Why

`tools/rules.py lint` (`cmd_lint`) checks rule filenames, frontmatter, tags, the four-part body and dead links, but has no home or absolute-path check. So a green library lint says nothing about a SKILL.md body path. `bin/check.sh` runs both checks, so the gap shows only when `lint-skills.py` runs.[^pr218]

## Verify

- `bin/lint-skills.py` :: `absolute path`
- `modules/best-practices/tools/rules.py` :: `def cmd_lint`
