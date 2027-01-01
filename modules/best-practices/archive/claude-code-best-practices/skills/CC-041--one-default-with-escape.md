---
type: Best-Practice Rule
title: One default with an escape hatch
description: One default approach with an escape hatch, not a menu.
tags: [prompting]
x-bp-when: skills
---

**What.** Give one default approach and name the exception, not a menu of
equivalent options.

**Why.** A menu hands the choice back to Claude with no basis for it, so
it varies between runs.

**How.**

```markdown
Use pdfplumber. For scanned PDFs, use pdf2image with pytesseract instead.
```

**When NOT to apply.** When the choice depends on facts only the user has,
name the deciding factor.
