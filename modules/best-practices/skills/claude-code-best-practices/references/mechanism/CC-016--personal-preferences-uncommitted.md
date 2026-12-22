---
type: Best-Practice Rule
title: Personal preferences stay out of committed files
description: Personal preferences and permission grants (`CLAUDE.local.md`, `.claude/settings.local.json`) stay out of committed project files.
tags: [configuration, dev-environment]
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:36.248745Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:36.248745Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
sources:
  - {id: "changelog-3677", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L3677"}
  - {id: "changelog-3389", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L3389"}
---

**What.** Preferences of one developer (tone, editor habits, personal
shortcuts) go in the user-level `CLAUDE.md` or `CLAUDE.local.md`, not in a
committed project file. Personal permission grants (allow rules, "don't ask
again" answers, local plugin toggles) go in `.claude/settings.local.json`,
and both local files stay untracked.

**Why.** A committed file applies to everyone on the project; one
person's preference becomes everyone's instruction, and can conflict with
theirs ([CC-009](../instructions/CC-009--no-contradicting-instructions.md)).
A tracked `settings.local.json` puts one person's allow rules into every
clone; since 2.1.323 a "don't ask again" rule that would be saved to a
git-tracked `settings.local.json` lasts for the session only, and a committed
copy could be treated as the user's own when Claude Code started in certain
subfolders (fixed in 2.1.325).

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L3677
> Changed "don't ask again" so an allow rule that looks like it holds a secret, or would be saved to a `settings.local.json` that git tracks, lasts for the session only and isn't saved

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L3389
> Fixed a case where a committed `.claude/settings.local.json` could be treated as the user's own when Claude Code was started in certain subfolders of a repository

**How.** Move "I prefer terse answers" from `CLAUDE.md` to
`~/.claude/CLAUDE.md` or `CLAUDE.local.md`. Check that neither local file
is tracked: `git ls-files -- .claude/settings.local.json CLAUDE.local.md`
prints nothing. If it lists one, run `git rm --cached <file>` and add the path
to the project `.gitignore`; Claude Code's global ignore for
`.claude/settings.local.json` does not cover every clone or tool.

**When NOT to apply.** Team-agreed conventions belong in the committed
file even if one person proposed them.
