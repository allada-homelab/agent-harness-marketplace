---
type: decision
title: The artifacts folder moved twice, and old pages stay where they are
description: "An older artifact page is not in the folder that artifactctl.py prepare prints: the default moved from ~/.cache to $DSH_HOME, and since 0.4.0 to the user's data directory, with no migration."
tags: [artifacts, paths, modules]
generated: {by: okf-wiki/unknown, at: 2026-12-29T20:20:00Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-29T20:13:30Z, commit: b31282a8c696}
sources:
  - {resource: modules/artifacts/skills/artifacts/artifactctl.py, id: s1}
  - {resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/93, id: s2}
  - {resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/450, id: s3}
---

# The artifacts folder moved twice, and old pages stay where they are

## Context

`prepare` prints one folder per project. Its default root follows no harness on purpose: a page has to outlive the harness that made it.

## Decision

Since artifacts 0.4.0 the root is `$AGENT_ARTIFACTS_DIR`, else `agent-artifacts/` in `$XDG_DATA_HOME` (`$HOME/.local/share` when that is unset)[^s1][^s3]. Existing pages are not moved. To find an older one, look in the earlier roots:

| Module version | Root |
|---|---|
| before 0.1.5 | `$HOME/.cache/agent-artifacts/<folder name>/`[^s2] |
| 0.1.5 to 0.3.2 | `$DSH_HOME/artifacts/<key>/`, by default `$HOME/.dsh/artifacts/<key>/`[^s2] |
| 0.4.0 and later | `$HOME/.local/share/agent-artifacts/<key>/`[^s3] |

`<key>` is the project path with `/` as `-`, wrapped in `--`, and it did not change between the last two.

## Rejected

Moving the old pages: one machine held three folders, and a migration step would stay in the code for good[^s3].

## Verify

- `modules/artifacts/skills/artifacts/artifactctl.py` :: `artifacts_root`
- `modules/artifacts/test/test_artifactctl.py` :: `test_prepare_defaults_to_the_users_data_directory`
