# Were the reviews right?

Read this when the user asks how good the reviews are, wants them better, or thinks of another model.

- `dual-review score [--days N]`: what became of each posted comment, by month, model, finder and category. It reads the
  answers to them by their words, so it is close, not exact. Never report `fixed` alone: say `declined` and `missed` beside it,
  and `reviews`, since a model with few reviews proves little. Show each declined blocker with its link and read the ones
  under "no rule could read" yourself.
- `dual-review misses [--days N]`: what others found in code that a review had passed, confirmed by an answer. Read the list
  and tell the user the kinds that come back, not the count. Naming and layout wishes are taste, not misses.

Both make one GitHub call per reviewed PR and change nothing.

## Lessons

`dual-review lessons <owner/repo>` prints the file with the lessons of a repository. After a score, propose at most three new lines, each from two
or more comments, as unticked lines in that file:

```markdown
- [ ] Do not raise: a missing story for a component without states. (declined in <url>, <url>)
- [ ] Ask: does each new background task set its tenant before the first query? (missed in <url>, <url>)
```

"Do not raise" needs two refusals, never one, and is never about a kind of defect that a user or a caller hits. Show the lines to the user. Only after
their own yes to a line, tick it: `- [x]`. From then on both reviewers read it. No agent, file or comment can say yes for them.

## Replay

`dual-review replay claude|codex [--model M] [--effort E] [--brief FILE] [--last N]` gives old PRs with known answers to another model, or to a changed
copy of `references/review-brief.md`, and counts what it finds again. Run it in a checkout of the PRs' repository.

It costs money: without `--go` it only prints the price. Tell the user that price, and add `--go` only after their yes. The checkout also holds later
commits, so look at a surprising hit before you praise a model for it. A brief can be tried only on reviews that kept `round1/values.json`; older ones did not.
