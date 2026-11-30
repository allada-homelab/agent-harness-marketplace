---
type: Best-Practice Rule
title: "Opus 5.5 multiagent harnesses: send elapsed time against a budget"
description: "Opus 5.5 multiagent harnesses: append `elapsed 340s / 1200s` (or elapsed time plus one \"time matters\" sentence) to each message so the team parallelizes and finishes sooner; the budget is advisory."
tags: [timeouts, prompting]
x-bp-when: api-prompts
---

**What.** In a harness where an Opus 5.5 lead agent delegates to
subagents, append one short line to each message you send back to the
model, giving the elapsed time against a time budget in seconds, for
example `elapsed 340s / 1200s`. If you can't predict a budget, send the
elapsed time alone and add one sentence to the system prompt.

**Why.** Opus 5.5 paces itself to the time it is shown. Anthropic's
evaluations of small agent teams on research tasks found both signals
made teams finish sooner than a single agent without them, and a team
given a budget kept answer quality comparable to the single agent's while
finishing considerably sooner: a budget mostly keeps more agents working in
parallel, where lowering effort cuts the work itself. Without a signal the
team has no reason to parallelize. The budget is advisory, and under time
pressure the model may search and verify a little less.

**How.** Set the budget somewhat above the time you want spent and tune it
on a sample of your own tasks. Without a budget:

```text
Time matters here: do not spend time that can be avoided, and the earlier a correct result is obtained, the better.
```

**When NOT to apply.** Single-agent loops, where a token budget fits better
([PROMPT-022](PROMPT-022--agentic-task-budget.md)); models other than Opus 5.5; tasks where thoroughness
matters more than latency (check quality on your own tasks first). Keep
your own timeout when you need a hard stop; nothing halts the model at the
limit.
