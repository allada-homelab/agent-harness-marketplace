---
type: Best-Practice Rule
title: Say whether to act or advise
description: Say whether to act or advise.
tags: [prompting]
x-bp-when: api-prompts
---

**What.** Make the request's mode explicit: "change this function", not
"can you suggest changes".

**Why.** Current models follow instructions precisely; "suggest" gets
suggestions when you wanted edits, and vice versa.

**How.** In a system prompt, say which is the default: "Make the changes
directly unless the user asks for suggestions."

**When NOT to apply.** Never — leaving action vs advice ambiguous causes
models to either make unwanted edits or stop at suggestions when changes
were expected.
