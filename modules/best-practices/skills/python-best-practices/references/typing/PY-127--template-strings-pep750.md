---
type: Best-Practice Rule
title: Use PEP 750 template strings (`t"..."`) for safe SQL/HTML/shell interpolation
description: Prefer PEP 750 template strings (`t"..."`) over f-strings for SQL, HTML, and shell libraries that accept `string.templatelib.Template`.
tags: [input-validation, sql]
x-bp-requires: python>=3.14
---

**What.** On Python 3.14+, use template strings (`t"..."`,
[PEP 750](https://peps.python.org/pep-0750/), `string.templatelib.Template`)
when writing or calling DSL sinks — SQL builders, HTML renderers, shell
wrappers, structured loggers — that must distinguish static template text from
interpolated runtime values. Never build SQL, HTML, or shell strings with
f-strings (`f"..."`).

**Why.** An f-string evaluates eagerly to a plain `str`, erasing the boundary
between trusted literal syntax and untrusted data — the root cause of SQL
injection, XSS, and shell injection. A `t"..."` literal evaluates to a
`Template` object preserving separate `.strings` and `.interpolations`
(each with `.value`, `.expression`, `.conversion`, `.format_spec`), so the
receiving sink can parameterize SQL placeholders, escape HTML entities, or
`shlex.quote` arguments structurally without trusting every caller to remember
escaping. Pairs with PY-122 (`LiteralString`) when no inline interpolation is
needed.

**How.**

```python
import html
from string.templatelib import Interpolation, Template


def render_html(template: Template) -> str:
    parts: list[str] = []
    for item in template:
        if isinstance(item, Interpolation):
            parts.append(html.escape(str(item.value), quote=True))
        else:
            parts.append(item)
    return "".join(parts)


user_name = '<script>alert(1)</script>'
safe = render_html(t"<p>Hello, {user_name}!</p>")
# '<p>Hello, &lt;script&gt;alert(1)&lt;/script&gt;!</p>'
```

For SQL drivers that accept `Template` (or a thin wrapper converting each
`Interpolation` to `?`/`%s` plus a params tuple), pass `t"SELECT * FROM users WHERE id = {user_id}"` directly to the sink rather than formatting a `str`.

**When NOT to apply.** Codebases supporting Python < 3.14 (`t"..."` is a
syntax error before 3.14; use explicit parameterized queries + `LiteralString`
per PY-122, `markupsafe` / Jinja autoescaping for HTML, and argv lists for
`subprocess` per PY-131). Plain user-facing display strings with no injection
boundary still belong in ordinary f-strings.
