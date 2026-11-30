---
type: Best-Practice Rule
title: Introspect stuck async apps with `python -m asyncio ps` / `pstree`
description: Introspect stuck async apps with `python -m asyncio ps <pid>` / `pstree <pid>` (3.14+) instead of adding instrumentation.
tags: [asyncio, observability]
x-bp-when: asyncio
x-bp-requires: python>=3.14
---

**What.** Python 3.14 ships `python -m asyncio ps <pid>` and
`python -m asyncio pstree <pid>` — CLI tools that attach to a running
process and print all active asyncio tasks, their coroutine stacks, and
await chains, with no code changes. Programmatic equivalents:
`asyncio.print_call_graph()` / `capture_call_graph()`; `pdb.set_trace_async()`
for interactive async debugging.

**Why.** Diagnosing a deadlocked or hung async service used to mean
adding ad-hoc logging or a task dump and redeploying. `pstree <pid>`
shows the await graph of a *live* process directly, so you can see which
task is stuck on what without touching the code.

**How.**

```bash
python -m asyncio pstree 12345    # await-chain tree for a running process
python -m asyncio ps 12345        # flat task list
```

**When NOT to apply.** Pre-3.14 runtimes (the subcommands don't exist),
and environments where you can't attach to the target process (locked-down
containers without ptrace).
