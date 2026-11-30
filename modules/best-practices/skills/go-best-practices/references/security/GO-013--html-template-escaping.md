---
type: Best-Practice Rule
title: Escape untrusted HTML with `html/template`, never `text/template`
description: Escape untrusted HTML with `html/template`, never `text/template`.
tags: [input-validation]
x-bp-when: html
---

**What.** When rendering data into HTML (a web page, an email body), use
`html/template`. It contextually autoescapes every value based on where it
appears — element text, attribute value, URL, inline script/JSON — where
`text/template` writes values verbatim.

**Why.** Untrusted data through `text/template` is stored/reflected XSS: an
attacker-controlled string like `<script>alert(document.cookie)</script>` is
shipped verbatim into the page. `html/template`'s contextual escaping is the
entire point — it escapes correctly in attributes, `style`, CSS URLs, and
inline JS, not just the `&<>` set. The two APIs look identical at the call
site, so the wrong choice is silent until someone demonstrates the XSS.

**How.**

```go
import "html/template"

t, err := template.New("page").Parse(`<title>{{.Title}}</title><div>{{.Body}}</div>`)
if err != nil {
	return err
}
if err := t.Execute(w, Page{Title: userTitle, Body: userHTML}); err != nil {
	return err
}
```

Escaping is automatic per field and context. `template.HTML`, `template.URL`,
`template.JS` are typed opt-outs — each one is a place where you assert the
value is trusted; comment why.

**When NOT to apply.** `text/template` is correct for non-HTML output: code
generation, config files, plain-text emails, CLI help. If you render *trusted*
markup you control end-to-end (e.g. output of your own sanitizing Markdown
renderer), a typed exception around that value is acceptable — but never put
raw user content behind `template.HTML`.
