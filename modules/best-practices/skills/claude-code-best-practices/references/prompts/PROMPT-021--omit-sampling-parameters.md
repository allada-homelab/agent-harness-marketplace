---
type: Best-Practice Rule
title: Omit sampling parameters
description: "Omit `temperature`, `top_p` and `top_k`: Claude 4.7 and later accept only the defaults, and API version `2026-10-21` rejects them on every model."
tags: [compatibility, deprecation]
x-bp-when: api-prompts
---

**What.** Don't send `temperature`, `top_p` or `top_k`. Claude Opus 4.7
and later models accept only the default values; the Opus 5.5 migration
guide lists the three as removed. Under API version `2026-10-21`, a
request that sends any of them returns a 400 on every model, even at the
default value.

**Why.** Code that sets `temperature: 0` for "deterministic" output
breaks on the new models and the new API version, and it never
guaranteed identical outputs on earlier models either. On a model that
still accepts other values (Sonnet 4.6 under `2023-06-01`), the setting
has no replacement once removed.

**How.** Delete the parameters; steer variety and consistency in the
prompt or with `effort`.

```diff
 client.messages.create(
     model="claude-opus-5-5",
     max_tokens=16000,
-    temperature=0,
     messages=messages,
 )
```

**When NOT to apply.** A request on an older model (Sonnet 4.6) that
relies on a non-default value can stay on API version `2023-06-01` and
keep it.
