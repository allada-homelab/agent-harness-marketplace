# dual-agent-pr-review

Review a GitHub PR with Claude Code and a second reviewer in parallel, then reconcile their findings
into one consensus set. Ships the `dual-agent-pr-review` skill (`/dual-agent-pr-review` on Claude Code):
runs two independent CLI reviewers over the same PR snapshot, builds a Venn of agreed / claude-only
/ peer-only findings, lets the two argue every finding one of them would fix before the merge, and verifies every
survivor against the code before reporting.

The second reviewer is Codex for the first review of a PR of 300 or more changed lines, while the
Codex account's limit has room (read live, without a model call), and Claude Sonnet otherwise.
`--peer codex|sonnet|agy` or `DUAL_REVIEW_PEER` names one instead (`agy` is Antigravity). A commit
that already has a finished review is not reviewed again unless you force it.

Beside the diff, the reviewers get what they cannot look up without a network: the PR's failing
checks with the end of their logs, the installed version of each library beside the one the PR
locks, and a few questions picked from the diff (a removed test, a changed query, a new route or
tool, a new code file).

Requires the `claude`, `gh`, `jq` and `python3` CLIs on `PATH`, plus `codex` or `agy` when that is the second reviewer.

This module is claude-only.

## Install

- Claude Code: `/plugin marketplace add allada-homelab/agent-harness-marketplace` then
  `/plugin install dual-agent-pr-review@agent-harness-marketplace`
