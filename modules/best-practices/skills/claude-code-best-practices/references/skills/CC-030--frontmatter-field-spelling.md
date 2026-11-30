---
type: Best-Practice Rule
title: Field names spelled exactly
description: Frontmatter field names are spelled exactly; unknown fields are silently ignored.
tags: [schema, error-handling]
x-bp-when: skills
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

**How.** Compare each key against the list; `disable_model_invocation`
(underscores) is a different, unknown key.

**When NOT to apply.** A skill written for another harness follows that
harness's field list as well.
