---
type: Best-Practice Rule
title: Structure with XML tags; documents first, query last
description: XML tags separate instructions, context, examples and inputs; long documents first, query last.
tags: [prompting, context-budget]
x-bp-when: api-prompts
---

**What.** Separate instructions, context, examples and inputs with XML
tags. Put long documents at the top of the prompt and the query at the
end.

**Why.** Tags keep the model from confusing an input document's text with
instructions. Anthropic's guidance is that queries placed after long
documents get better responses than queries placed before them.

**How.**

```xml
<documents><document index="1">…</document></documents>
<instructions>Summarize the risks in the contract above.</instructions>
```

**When NOT to apply.** Short prompts with a single input need no tags.
