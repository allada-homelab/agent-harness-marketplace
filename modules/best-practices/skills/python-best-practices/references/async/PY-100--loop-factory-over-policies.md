---
type: Best-Practice Rule
title: Configure the loop with `loop_factory`, not event loop policies
description: Configure the event loop with `asyncio.run(..., loop_factory=...)` / `asyncio.Runner(loop_factory=...)`, not `set_event_loop_policy`, a policy subclass or `uvloop.install()`; the policy system is deprecated and slated for removal in 3.16.
tags: [asyncio, deprecation]
x-bp-when: asyncio
x-bp-requires: python>=3.12
---

**What.** Don't call `asyncio.set_event_loop_policy()` or subclass
the `*EventLoopPolicy` classes to choose or configure the event
loop. Pass a `loop_factory` instead:
`asyncio.run(main(), loop_factory=...)` or
`asyncio.Runner(loop_factory=...)`. For example,
`loop_factory=uvloop.new_event_loop` replaces `uvloop.install()`,
and `loop_factory=asyncio.SelectorEventLoop` replaces
`WindowsSelectorEventLoopPolicy`.

**Why.** The policy system is deprecated and "will be removed
in Python 3.16; from there on, an explicit *loop_factory* is needed
to configure the event loop"
([docs](https://docs.python.org/3/library/asyncio-runner.html#asyncio.run)).
The docs already recommend "to use *loop_factory* to configure the
event loop instead of policies". On 3.15.2 the call warns:

```
DeprecationWarning: 'asyncio.set_event_loop_policy' is deprecated and slated for removal in Python 3.16
```

Code that still sets a policy breaks on the first 3.16 upgrade.
Policies are also process-global, so one library's
`set_event_loop_policy` call silently changes the loop for the
whole program.

**How.**

```python
import asyncio

async def main() -> None: ...

# was: asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)

# was: uvloop.install(); asyncio.run(main())
import uvloop
asyncio.run(main(), loop_factory=uvloop.new_event_loop)
```

Grep for `set_event_loop_policy`, `EventLoopPolicy` and
`uvloop.install` to find the call sites.

**When NOT to apply.** Projects that still support Python 3.11,
where `asyncio.run()` has no `loop_factory` parameter (3.12 added
it). `asyncio.Runner(loop_factory=...)` exists from 3.11 and is the
bridge there.
