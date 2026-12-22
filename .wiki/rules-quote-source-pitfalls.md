---
type: gotcha
title: rules.py Source quote pitfalls
description: "rules.py quotes merges consecutive > lines into one quote and never checks #anchor fragments; since best-practices 0.34.0 lint rejects a URL-less Source, but a URL without a quote is unchecked."
tags: [best-practices, sources]
generated: {by: okf-wiki/unknown, at: 2026-12-21T19:30:42Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T15:45:50Z, commit: 5261d56f3701}
  - {by: okf-wiki/unknown, at: 2026-12-21T19:30:42Z, commit: 90768bbdc14b}
sources:
  - {id: s1, resource: modules/best-practices/tools/rules.py, title: SOURCE_RE and SOURCE_NO_URL_RE in rules.py}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/322, title: CC-091 empty Source line fix}
  - {id: s3, resource: https://code.claude.com/docs/en/permissions, title: heading id path-rules-that-never-match}
  - {id: s4, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/328, title: "check every quoted citation, lint Source with no URL (best-practices 0.34.0)"}
---

# rules.py Source quote pitfalls

## Symptom

A rule's quote is reported missing or never checked, yet `validate` and lint pass. In CC-091, `Source: ` had no URL from best-practices 0.28.0 until PR #322 fixed it.[^s2] PR 328 (0.34.0) then made lint reject a URL-less `Source:` and check quotes cited mid-sentence or in indented list items.[^s4]

## What fails

- A `Source:` with a URL but no `>` quote is legal and unchecked; CONVENTIONS.md does not require a quote (GO-026, GO-027, REPO-021).[^s1]
- `SOURCE_RE` captures the whole run of consecutive `>` lines as one quote. Two quotes under one `Source:` line are therefore one quote, and three citation editors saw quotes reported MISSING until they split them into separate `Source` blocks.[^s1]
- The `#anchor` fragment of a URL is never checked. Code.claude.com anchors are custom ids, not heading slugs: the heading "Write(path), Glob(path), and Grep(path) rules don't match" has id `path-rules-that-never-match`, not its slug.[^s3]
- History: before 0.34.0, `SOURCE_RE` matched only at column 0, so 15 quotes cited mid-sentence or in indented list items were never checked, and a URL-less `Source:` was skipped silently. Now `rules.py quotes` checks 297 quotes with 0 missing (was 282).[^s4]

## What works

- Give every quote its own `Source: <url>` line followed by a blank line and its `>` lines.
- Lint now errors on a `Source:` with no URL: "a `Source:` has no URL after it, so `rules.py quotes` skips its quote".[^s4]
- Check a fragment by fetching the HTML page and matching `id="..."`. All 52 code.claude.com anchors were checked this way on 2026-12-21.[^s3]

## Why

`SOURCE_RE` (`\bSource: <?([a-z]+://[^\s>]+?)>?[):]*\n(?:[ \t]*\n)?((?:[ \t]*>.*\n?)+)`) matches at any indentation and takes the whole `>` run, so a multi-line quote merges. `SOURCE_NO_URL_RE` flags a `Source:` followed by no URL.[^s1][^s4] The fragment check is absent, so a slug copied from a heading can point nowhere without any tool noticing.[^s3]

## Verify

- `modules/best-practices/tools/rules.py` :: `SOURCE_NO_URL_RE = re.compile(`
