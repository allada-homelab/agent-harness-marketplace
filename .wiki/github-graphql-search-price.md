---
type: gotcha
title: GitHub GraphQL search costs by what it could return, not what it finds
description: "gh api graphql fails with API rate limit exceeded: GitHub prices a search by what it could return, so nested first: lists cost many points; ask by address instead."
tags: [github, gh, cost]
triggers:
  commands: [gh api graphql]
  paths: [modules/software-factory/scripts/my_prs.py]
generated: {by: okf-wiki/unknown, at: 2026-12-25T08:27:48Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-25T08:27:48Z, commit: 86731c79224e}
sources:
  - {id: s1, resource: "GitHub.com GraphQL API and gh 2.107.0, dry runs and rate-limit reads observed 2026-12-25 (maintainer session; no link)", title: dry-run costs and rateLimit readings quoted in Symptom and What fails}
  - {id: s2, resource: "GitHub.com GraphQL API and gh 2.107.0, reported 2026-12-25 by a reviewer's dry runs in the same session (no link)", title: "reported: one pull request by address cost 1 point, ten cost 6; not re-measured"}
---

# GitHub GraphQL search costs by what it could return, not what it finds

## Symptom

`gh api graphql` answers "API rate limit already exceeded" while `gh api rate_limit` (REST) still shows about 3,280 points left for GraphQL (GitHub.com GraphQL API, gh 2.107.0, observed 2026-12-25).[^s1] Asking `gh api graphql -f query='{rateLimit{remaining used resetAt}}'` three times in a row returned remaining 0, 3184, 0 with two different resetAt times, so one reading is no proof that points are left.[^s1]

## What fails

A search of open pull requests with nested lists is priced high. `search(type:ISSUE, first:100)` over pull requests with files, commits, reviews, comments and `reviewThreads(first:50){nodes{comments(last:1){…}}}` cost 56 points in a dry run.[^s1] The same query with `reviewThreads(first:20)` cost 26 and with `first:10` cost 16. A search with labels only cost 1; one with the check rollup cost 2.[^s1] That search returned about 45 pull requests, not 100, and few had many review threads.

## What works

Price a new query before a program polls with it: add `rateLimit(dryRun:true){cost}` to the query, which costs nothing.[^s1] Keep nested `first:` small and fetch the rest only for the few pull requests that have more. When the addresses are known, ask by address: `resource(url:…){… on PullRequest{…}}` for one pull request with all those fields cost 1 point and ten cost 6.[^s2]

## Why

GitHub prices the sizes that the query asks for, `first:` times nested `first:`, before it looks for anything. The same nested query cost 51 points for a search that finds 60 pull requests and 51 for one that finds none (dry runs, 2026-12-25).[^s1]

## Verify

- `modules/software-factory/scripts/my_prs.py` :: `SEARCH`
