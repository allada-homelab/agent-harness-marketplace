---
type: Best-Practice Rule
title: Plugin skill names are namespaced
description: Plugin skills are namespaced `/plugin:skill`.
tags: [packaging, compatibility]
x-bp-when: plugins
---

**What.** Plugin skills are namespaced as `/plugin:skill`; the
frontmatter `name` sets only the last segment.

**Why.** Documentation and other skills that refer to `/skill` alone can
collide with another command of the same name; the namespaced form is
unambiguous.

**How.** Refer to `/my-plugin:deploying` in docs and cross-references.

**When NOT to apply.** The bare `/skill` works when nothing else uses the
name, so interactive use can stay short.
