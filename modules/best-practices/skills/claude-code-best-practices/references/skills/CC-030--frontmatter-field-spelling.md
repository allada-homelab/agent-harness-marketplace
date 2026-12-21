---
type: Best-Practice Rule
title: Field names spelled exactly
description: Frontmatter field names are spelled exactly; unknown fields are silently ignored.
tags: [schema, error-handling]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:38.970344Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:33.134402Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:38.970344Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Use only these frontmatter fields, spelled exactly: `name`,
`description`, `when_to_use`, `argument-hint`, `arguments`,
`disable-model-invocation`, `user-invocable`, `allowed-tools`,
`disallowed-tools`, `model`, `effort`, `context`, `agent`, `background`,
`hooks`, `paths`, `shell`, `metadata`, `license`, `compatibility`. A
skill uploaded to claude.ai or the Skills API may use only `name`,
`description`, `license`, `compatibility`, `metadata` and
`allowed-tools`.

**Why.** Claude Code ignores an unrecognized field without reporting an
error, so a typo (`disable-model-invokation`) silently disables the
setting. On claude.ai and the Skills API the opposite holds: any other
field is a hard upload error.

Source: https://code.claude.com/docs/en/skills#using-skill-frontmatter-outside-claude-code
> If you include any field the spec doesn't allow, packaging or upload fails with a hard error instead of ignoring the field:

**How.** Compare each key against the list; `disable_model_invocation`
(underscores) is a different, unknown key.

**When NOT to apply.** A skill written for another harness follows that
harness's field list as well.
