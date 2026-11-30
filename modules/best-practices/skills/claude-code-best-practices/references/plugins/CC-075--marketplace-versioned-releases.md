---
type: Best-Practice Rule
title: Marketplaces version their releases
description: Marketplaces have `marketplace.json` and versioned releases.
tags: [versioning, publishing]
x-bp-when: plugins
---

**What.** A marketplace has `.claude-plugin/marketplace.json` and
publishes versioned releases.

**Why.** Without versions, users can't pin a known-good state or tell
whether an update changed anything.

**How.** Bump each plugin's `version` on every change and tag releases.

**When NOT to apply.** Never publish an unversioned marketplace — without
explicit versions, users cannot pin, roll back, or audit changes.
