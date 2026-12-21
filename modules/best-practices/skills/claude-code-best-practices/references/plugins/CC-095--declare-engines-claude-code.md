---
type: Best-Practice Rule
title: Declare `engines["claude-code"]` when a plugin needs a minimum Claude Code
description: A plugin that relies on a newer Claude Code feature declares its supported range in `plugin.json` under `engines["claude-code"]`.
tags: [packaging, versioning]
x-bp-when: plugins
x-bp-requires: claude-code>=2.1.323
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:16.591648Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:12.131221Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:16.591648Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** A plugin that relies on a Claude Code feature newer than its users'
floor declares the supported range in `.claude-plugin/plugin.json` under
`engines["claude-code"]`, for example `">=2.1.323"`.

**Why.** Clients outside the range don't install, update or load the plugin,
and install and update pick the newest version that fits, so an old client
is not left with a half-working plugin.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added `engines["claude-code"]` to `plugin.json`: plugins outside their stated Claude Code version range are not installed, updated or loaded, and install and update pick the newest version that fits

**How.**

```json
{ "name": "my-plugin", "version": "1.2.0", "engines": { "claude-code": ">=2.1.323" } }
```

Run `claude plugin validate` in CI ([CC-073](CC-073--plugin-validate-eval-ci.md)).
Observed on Claude Code 2.1.353: `">=2.1.323"` validates with no engines
diagnostic; `"garbage"` fails with `engines.claude-code: Must be a version
range such as ">=2.1.0"; got "garbage". It will be ignored at load time.`
Install-time rejection by an out-of-range client was not exercised.

**When NOT to apply.** A plugin that uses only features every supported
client has needs no range. Clients older than 2.1.323 do not enforce the
range (inferred; not run on an older pin).
