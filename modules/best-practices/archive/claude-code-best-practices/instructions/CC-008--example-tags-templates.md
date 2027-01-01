---
type: Best-Practice Rule
title: Concrete examples and templates in `<example>` tags
description: When format matters, provide a template or three to five diverse, concrete examples in `<example>` tags and state how strictly to follow them.
tags: [prompting]
---

**What.** When output format matters, give a template or three to five diverse,
concrete input/output examples wrapped in `<example>` tags, and state how
strictly to follow the shape (exact template for machine-parsed output vs a
flexible starting shape for prose documents).

**Why.** Examples and templates fix structure and detail level far more
reliably than prose descriptions. A single example gets copied too literally;
several diverse ones show what varies and what stays fixed. XML tags prevent
example text from being read as live instructions, and stating strictness
avoids rigid copying when adaptation is wanted (or drift when exact schema
compliance is required).

**How.**

```markdown
Follow this commit format strictly:
<example>
Input: Fixed dates displaying wrong in reports
Output: fix(reports): correct timezone conversion in date formatting
</example>
<example>
Input: Added JWT login
Output: feat(auth): add JWT-based login
</example>
```

For document templates, state flexibility explicitly ("Use this section order
as a sensible default; omit sections that don't apply") versus strict machine
output ("Use this exact template and keys without adding commentary").

**When NOT to apply.** Free-form output with no required shape needs no
examples or template.
