---
type: Best-Practice Rule
title: Marketplaces version their releases
description: Marketplaces have `marketplace.json` and versioned releases.
tags: [versioning, publishing]
x-bp-when: plugins
generated: {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:12.016771Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** A marketplace has `.claude-plugin/marketplace.json` and
publishes versioned releases.

**Why.** Without versions, users can't pin a known-good state or tell
whether an update changed anything. Since 2.1.340, most edits to a
third-party marketplace's listing for a plugin reach users only with a new
plugin version or a reinstall, so a change shipped without a `version` bump
may never arrive.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed plugins from third-party marketplaces: most edits to a plugin's marketplace listing now reach you only with a new version or a reinstall

**How.** Bump each plugin's `version` on every change and tag releases.

**When NOT to apply.** Never publish an unversioned marketplace — without
explicit versions, users cannot pin, roll back, or audit changes.
