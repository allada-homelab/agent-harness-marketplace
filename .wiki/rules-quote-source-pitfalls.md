---
type: gotcha
title: rules.py Source quote pitfalls
description: "rules.py silently skips a quote whose Source line has no URL, merges consecutive > lines into one quote, and never checks #anchor fragments, so lint stays clean."
tags: [best-practices, sources]
generated: {by: okf-wiki/unknown, at: 2026-12-21T15:45:50Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T15:45:50Z, commit: 5261d56f3701}
sources:
  - {id: s1, resource: modules/best-practices/tools/rules.py, title: SOURCE_RE requires a URL and captures the whole > run}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/322, title: CC-091 empty Source line fix}
  - {id: s3, resource: https://code.claude.com/docs/en/permissions, title: heading id path-rules-that-never-match}
---

# rules.py Source quote pitfalls

## Symptom

A rule's quote is reported missing or never checked, yet `validate` and lint pass. In CC-091, `Source: ` had no URL from best-practices 0.28.0 until PR #322 fixed it.[^s2]

## What fails

- A `Source:` line with no URL does not match `SOURCE_RE`, so its quote is skipped with no error. Lint has no Source check.[^s1][^s2]
- `SOURCE_RE` captures the whole run of consecutive `>` lines as one quote. Two quotes under one `Source:` line are therefore one quote, and three citation editors saw quotes reported MISSING until they split them into separate `Source` blocks.[^s1]
- The `#anchor` fragment of a URL is never checked. Code.claude.com anchors are custom ids, not heading slugs: the heading "Write(path), Glob(path), and Grep(path) rules don't match" has id `path-rules-that-never-match`, not its slug.[^s3]

## What works

- Give every quote its own `Source: <url>` line followed by a blank line and its `>` lines.
- Check a fragment by fetching the HTML page and matching `id="..."`. All 52 code.claude.com anchors were checked this way on 2026-12-21.[^s3]

## Why

`SOURCE_RE` (`^Source: <?([a-z]+://[^\s>]+)>?\n\n?((?:>.*\n?)+)`) needs a URL and takes the whole `>` run, so a missing URL drops the quote silently and a multi-line quote merges.[^s1] The fragment check is absent, so a slug copied from a heading can point nowhere without any tool noticing.[^s3]

## Verify

- `modules/best-practices/tools/rules.py` :: `SOURCE_RE = re.compile(`
