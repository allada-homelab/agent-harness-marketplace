---
type: Best-Practice Rule
title: Validate and evaluate in CI
description: "CI runs `claude plugin validate --strict` and `claude plugin eval` with a `--threshold`; the eval compares against a no-plugin baseline by default."
tags: [ci, testing, packaging]
x-bp-when: plugins
x-bp-requires: claude-code>=2.1.269
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:11.783924Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:11.783924Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Gate plugin CI on `claude plugin validate --strict` and
`claude plugin eval` with a pass threshold. `--strict` fails on warnings the
runtime tolerates, such as a `commands`, `outputStyles` or `workflows` entry
that never loads because of its extension, a marketplace entry whose `hooks`
is a file path or array, or a type error in a TypeScript hooks module.

**Why.** Validation catches manifests and frontmatter that don't parse, and
with `--strict` the entries that are silently ignored at load time. The
eval's no-plugin baseline arm proves the plugin actually improves task
outcomes rather than only adding context cost. Since 2.1.299 an eval run that
ends on an API error scores 0 and makes the suite exit 1, so an outage fails
the gate instead of passing it.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Fixed `claude plugin validate --strict` passing a `commands`, `outputStyles` or `workflows` file in `plugin.json` that never loads because of its extension (anthropics/claude-code#114158)

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Fixed `claude plugin eval` passing runs that the API refused: a run that ends on an API error now scores 0 without grading and makes the suite exit 1

**How.** Add both commands to the plugin repository's CI workflow:

```bash
claude plugin validate --strict .
claude plugin eval . --trust-plugin --threshold 0.85
```

`--threshold` exits 1 when any case scores below it; `--trust-plugin`
answers the first-run trust prompt for CI. The no-plugin baseline arm is the
default (`--ablation with-without`), so no flag turns it on. Observed on
Claude Code 2.1.353: `plugin eval --help` lists `--threshold`,
`--trust-plugin` and `--ablation` and has no `--baseline-off` or
`--min-pass-rate`. An eval run itself needs a model and was not run.

**When NOT to apply.** Never skip validation or baseline evaluation on a
published plugin — unvalidated manifests break silently on install and
unevaluated plugins drift into pure context overhead. On Claude Code
versions below 2.1.269, `claude plugin eval` is unavailable; still run
`claude plugin validate` and manual baseline checks ([CC-049](../skills/CC-049--skill-evals-on-off.md)).
