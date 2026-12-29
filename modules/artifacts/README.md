# artifacts

Local HTML artifacts for pi and Hermes. One skill (`artifacts`) carries Claude Code's artifact
craft — design, dataviz, diagramming — rewritten for a self-contained file with no hosting,
plus `artifactctl.py` (`prepare | check | render | open | card`, stdlib). Pages land in one folder per
project under `$AGENT_ARTIFACTS_DIR`, else `$XDG_DATA_HOME/agent-artifacts/`
(`~/.local/share/agent-artifacts/--home-d-GitRepos--/`), never inside a repo; `prepare --here` keeps a
git-excluded `.artifacts/` under the working directory instead. `open` shows a page in the
system browser, or prints its path where there is no display.

Off on Claude Code by default: Claude ships `artifact-design`, `artifact-diagramming`,
`dataviz` and `artifact-capabilities` built in, with a hosted Artifact tool.

## Provenance and re-sync

`references/` is a port of Claude Code **2.1.358**'s bundled skills (re-synced 2026-12-29 from
the original 2.1.292 port on 2026-10-07). The bodies are not on disk — they live in the binary
and `artifact-design` injects a random sample of 25 style cards into `{{cards}}` per session
(ported to `references/style-cards.md`, sampled with `artifactctl.py card`). To re-sync: load
`artifact-design`, `artifact-diagramming`, `dataviz` and `artifact-capabilities` via Claude
Code's Skill tool (or extract from the installed binary when the Artifact tool is inactive in
headless mode); `diff` against `references/dataviz/`, `references/diagramming.md`,
`references/style-cards.md`, and the `## Design` half of `references/design.md`; keep the
*Local page contract* rewrite at the top of `references/design.md` (and keep `theme switches`
out of the "Leave out" list so local pages and `templates/` stay consistent).

