---
type: Best-Practice Rule
title: Run `uv audit` in CI to scan the lockfile for known vulnerabilities
description: Run `uv audit --locked --preview-features audit-command` in CI (with SARIF upload on `always()`, `--script` for PEP 723 scripts, and centralized ignores in `[tool.uv.audit]`).
tags: [supply-chain, ci, dependencies]
x-bp-when: ci
x-bp-requires: "uv>=0.11.3 (preview: audit-command)"
---

**What.** `uv audit` queries the
[OSV vulnerability database](https://osv.dev/) (default) for every
package version in `uv.lock` and reports known CVEs / advisories.
Exit code is non-zero when findings are present, which makes it a
proper CI gate. Add it as a step alongside lint and tests.

`uv audit` is still **experimental**: uv prints "`uv audit` is
experimental and may change without warning. Pass `--preview-features
audit-command` to disable this warning." Pass that flag to acknowledge
it, and pin the uv version in CI so a flag or output change arrives as a
reviewed bump. Pass `--locked` too: without it, audit re-resolves and
may rewrite `uv.lock` instead of auditing the committed one, while
`--locked` fails if the lockfile is stale.

```bash
uv audit --locked --preview-features audit-command                         # non-zero on findings
uv audit --locked --preview-features audit-command --output-format json    # tooling / annotation
uv audit --locked --preview-features audit-command --output-format sarif   # GitHub code scanning
uv audit --locked --preview-features audit-command --no-dev                # skip the dev group
uv audit --locked --preview-features audit-command --script analyze.py     # locked PEP 723 script (UVP-024)
uv audit --locked --preview-features audit-command --ignore GHSA-xxxx-yyyy-zzzz  # accepted risk
```

`--ignore`, `--ignore-until-fixed` and `[tool.uv.audit]` need uv 0.11.3;
`--output-format json` needs 0.11.15 and `sarif` needs 0.11.22.

**Why.** A lockfile pinned today drifts into vulnerability over time —
PyPI publishes a CVE on `requests==2.31.0`, but your locked version
doesn't change until someone runs `uv lock --upgrade-package`. Without
an audit step, the only signal is a dependency-bot PR ("might want to
update this") or a security incident. `uv audit` makes "is my
lockfile shipping known vulnerabilities" a yes/no question with an
exit code:

1. **It runs against the lockfile, not the running environment.** Most pip-side scanners (`pip-audit`, `safety`) iterate the installed packages. `uv audit` reads `uv.lock` directly, so it works pre-install — fast, deterministic, and catches issues before you've spent the time syncing.
2. **It's first-party.** Cross-tool format drift between `uv.lock` and `requirements.txt` (UVP-014) means a generic scanner against an exported `requirements.txt` can miss URL deps, workspace members, or markers that uv resolved correctly. Native uv tooling sees the full graph, including locked PEP 723 scripts via `--script` (UVP-024).
3. **Source / format are configurable.** `--service-format osv` is the default; enterprises with private vulnerability feeds can point at their own service via `--service-url`. Centralizing waivers in `[tool.uv.audit]` in `pyproject.toml` (rather than scattering inline `--ignore` flags across CI YAML) keeps accepted risks version-controlled and reviewable, and `ignore-until-fixed` expires automatically once a patched version ships.

This rule is uv-side. For broader-spectrum scanning (including the
running container, system packages, SBOM generation), see
[PY-077](../../../python-best-practices/references/security/PY-077--cve-dependency-audit.md)
(`pip-audit`) in `python-best-practices` — they complement, not
replace each other.

**How.**

```yaml
# .github/workflows/audit.yml
name: Audit
on:
  push:
    branches: [main]
  pull_request:
  schedule:
    - cron: "0 6 * * *"          # daily, surfaces newly-disclosed CVEs
permissions:
  contents: read
  security-events: write         # needed only when uploading SARIF
jobs:
  audit:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@<40-char-commit-sha> # v5.0.0
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
          enable-cache: true
      # No sync needed — audit reads uv.lock directly.
      # `uv audit` writes SARIF to stdout (no -o flag) and exits 1 on findings,
      # so upload with always() or the report is lost exactly when it matters.
      - run: uv audit --locked --preview-features audit-command --no-dev --output-format sarif > audit.sarif
      - uses: github/codeql-action/upload-sarif@<40-char-commit-sha> # v3
        if: always()
        with:
          sarif_file: audit.sarif
```

For accepted-risk findings (e.g. a CVE that only affects a code path
you don't use), centralize the allowlist in `pyproject.toml` rather
than scattering `--ignore` flags across CI files:

```toml
[tool.uv.audit]
ignore = [
  "GHSA-xxxx-yyyy-zzzz",   # only triggers in code path we don't use; reviewed YYYY-MM-DD
]
ignore-until-fixed = [
  "CVE-2026-12345",        # accepted only while no fix exists upstream; expires when fixed
]
```

Use `--output-format json` for custom dashboards, and `--script <path>`
to audit locked PEP 723 scripts (`uv lock --script` first, UVP-024).

**When NOT to apply.** Two narrow cases:

1. **Air-gapped CI with no OSV access.** Point `--service-url` at an internal mirror, or run the audit on a network-attached runner that publishes findings into your air-gapped pipeline. Don't silently skip it.
2. **Repos consumed only as templates / scaffolding** that never ship deployable artifacts. The vulnerability set in a template repo's lockfile doesn't matter the same way; the audit cost is overhead.
