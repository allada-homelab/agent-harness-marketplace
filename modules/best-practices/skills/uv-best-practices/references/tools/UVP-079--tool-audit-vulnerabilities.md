---
type: Best-Practice Rule
title: Vulnerability-scan installed tools with `uv tool audit`
description: Vulnerability-scan installed tools with `uv tool audit`.
tags: [supply-chain, dependencies]
x-bp-when: tools
x-bp-requires: "uv>=0.12.2 (preview: audit-command), uv>=0.12.2 (preview: tool-install-locks)"
---

**What.** `uv tool audit <name>` or `uv tool audit --all` checks the
environments of tools installed with `uv tool install` against OSV, the
same database as `uv audit` (UVP-028), with the same `--ignore`,
`--ignore-until-fixed` and `--output-format sarif` options. It audits
only tools that have a lockfile, which `uv tool install` writes only with
the `tool-install-locks` preview feature, so reinstall tools with it
first.

**Why.** `uv audit` covers `uv.lock`, not the global CLIs on a
developer's `PATH`, which UVP-072 only checks for staleness. And a tool
installed without a lockfile is skipped with exit 0, which looks like a
clean audit: in uv 0.13.5, `uv tool audit --all` printed
`` Skipping tool `httpie` because it does not have a lockfile `` and
`No auditable tools installed`, then exited 0. Reinstalled with
`tool-install-locks`, the same `httpie==3.2.1` reported
`Found 2 known vulnerabilities` and exited 1.

**How.**

```bash
uv tool install --reinstall --preview-features tool-install-locks httpie
uv tool audit --all --preview-features audit-command,tool-install-locks
```

**When NOT to apply.** Tools that are project dependencies belong in
`[dependency-groups]` (UVP-040) and are audited by `uv audit` with the
lockfile. Both commands are preview and can change in any release.
