---
type: Best-Practice Rule
title: Validate and evaluate in CI
description: "`claude plugin validate` passes and `claude plugin eval` gates CI against its no-plugin baseline."
tags: [ci, testing, packaging]
x-bp-when: plugins
x-bp-requires: claude-code>=2.1.269
---

**What.** Gate plugin CI on `claude plugin validate` and `claude plugin eval`
run against its no-plugin baseline with a pass threshold.

**Why.** Validation catches manifests and frontmatter that don't parse;
the baseline comparison proves the plugin actually improves task outcomes
rather than only adding context cost.

**How.** Add both commands to the plugin repository's CI workflow:

```bash
claude plugin validate .
claude plugin eval --baseline-off --min-pass-rate 0.85
```

**When NOT to apply.** Never skip validation or baseline evaluation on a
published plugin — unvalidated manifests break silently on install and
unevaluated plugins drift into pure context overhead. On Claude Code
versions below 2.1.269, `claude plugin eval` is unavailable; still run
`claude plugin validate` and manual baseline checks ([CC-049](../skills/CC-049--skill-evals-on-off.md)).
