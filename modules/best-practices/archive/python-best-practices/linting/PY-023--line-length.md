---
type: Best-Practice Rule
title: "Line length: 88 default"
description: "Line length: 88 (ruff/black default). Don't fight the default unless your team already has a different standard."
tags: [linting, formatting]
---

**What.** Line length is `88` (the ruff/black default). Set it
explicitly anyway:

```toml
[tool.ruff]
line-length = 88
```

**Why.** 88 is "Black's choice for a reason": 10% wider than
PEP 8's 79, which removes most of the gratuitous line-wrapping
pain, but narrow enough that side-by-side diffs in GitHub still
fit on a laptop screen. It's the de facto standard for new Python
projects in 2026.

Three failure modes from picking something else:

1. **79 (PEP 8's original)** — pre-dates modern editors. Forces ugly continuation patterns (`(\n    long_argument,\n    other_arg,\n)`) on lines that would fit fine in any IDE.
2. **120 (some teams' preference)** — fits more on a line, but GitHub PR view is ~100 chars before horizontal scroll. Reviewers stop seeing the right side of long lines.
3. **No setting** — ruff's default is 88, but if your team flips to a different formatter or someone overrides locally, the file diff becomes noisy.

**How.**

```toml
[tool.ruff]
line-length = 88              # set explicitly
target-version = "py311"

[tool.ruff.format]
quote-style = "double"        # ruff format default; "single" or "preserve" also valid
indent-style = "space"
docstring-code-format = true  # format code blocks inside docstrings
```

**When NOT to apply.** Three real cases:

1. **Established codebase already at 100 or 120.** Don't switch — the cost of reformatting every file outweighs the benefit. Consistency within a project beats any specific value.
2. **Data-heavy code.** Files with lots of pandas chains, SQL queries, or scientific computation legitimately go long. 100 or 120 is reasonable for those projects.
3. **Library that publishes a docstring style guide.** If your project documents 100-char as the standard, keep it.

For *new* projects without an existing constraint: 88.
