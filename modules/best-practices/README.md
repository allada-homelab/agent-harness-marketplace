# best-practices

A library of domain best-practices skills, each carrying a stable, citable
rule index, plus one audit workflow over all of them. The rule skills activate
on their own when the relevant files or topics are in context; the audit is a
command: `/best-practices:best-practices-audit` on Claude Code,
`/skill:best-practices-audit` on pi, `/best-practices-audit` on dsh.

## What's inside

| Skill | Scope |
|---|---|
| [`containers-best-practices`](skills/containers-best-practices/) | Docker, dev containers, compose, buildx, container-side uv, Go, Node/TS/Bun/React, Rust, and standalone `./examples/` (`DOCKER-`, `COMPOSE-`, `DEVC-`, `BUILDX-`, `SEC-`, `UV-`, `GOC-`, `NODE-`, `RUST-`) |
| [`uv-best-practices`](skills/uv-best-practices/) | uv as a Python project tool — project shape, lockfile, environments, CI, tools, Python versions, migration (`UVP-`) |
| [`python-best-practices`](skills/python-best-practices/) | Python project conventions — layout, typing, linting, testing, async, logging, packaging (`PY-`) |
| [`fastapi-best-practices`](skills/fastapi-best-practices/) | FastAPI services — structure, models, settings, dependencies, lifespan, errors, security, async DB, testing, deployment, observability (`FAPI-`, `OBS-`, `API-`) |
| [`databases-best-practices`](skills/databases-best-practices/) | SQLite (connection PRAGMAs, WAL, writer/reader split, migrations) and PostgreSQL (pool sizing, migration locking and tests, row-lock order) (`SQLITE-`, `PG-`) |
| [`repo-best-practices`](skills/repo-best-practices/) | Repository hygiene — pre-commit, Dependabot, secret scanning, task-runner/CI parity, CODEOWNERS, GitHub Actions hardening (`REPO-`) |
| [`shell-best-practices`](skills/shell-best-practices/) | Shell scripts in bash and POSIX sh — structure, quoting, error handling, portability, security, and ShellCheck, shfmt and bats tooling (`SH-`) |
| [`go-best-practices`](skills/go-best-practices/) | Go — layout, errors, concurrency, `net/http`, security, modules, quality, testing (`GO-`) |
| [`grpc-best-practices`](skills/grpc-best-practices/) | gRPC — proto design, error model, deadlines, streaming, interceptors, security, tooling, performance (`GRPC-`) |
| [`qpkg-best-practices`](skills/qpkg-best-practices/) | QNAP QPKG packages — QDK build and metadata, static binaries for x86_64/ARM models, service scripts, install/upgrade/uninstall, QTS integration, signing and patching vendor packages (`QPKG-`) |
| [`claude-code-best-practices`](skills/claude-code-best-practices/) | Claude Code configuration — CLAUDE.md, rules, skills, subagents, hooks and permissions, output styles, plugins, MCP — plus a review procedure (`CC-`) |
| [`meta-best-practices`](skills/meta-best-practices/) | Format spec for the library — rule IDs, severity, entry structure, authoring tools |
| [`best-practices-audit`](skills/best-practices-audit/) | Whole-repo audit against every rule skill through a fill-in checklist (pass / fix / review / n/a per rule, split across agents by topic file), then per-finding approval of every fix |

Every rule is its own file, `skills/<skill>/references/<topic>/<ID>--<slug>.md`,
in [OKF v0.3](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md)
format: YAML frontmatter (`title`, `description`, `tags`, `x-bp-when`,
`x-bp-requires`) above the four-part body. Each topic's `index.md` lists its
rules with their one-line summaries, and the generated [`index.md`](index.md)
at this root lists every topic. Multiple skills can activate together — a
Dockerfile for a uv-based Python project hits both containers and uv.

What a `best-practices-audit` run does:

1. writes a checklist with `tools/rules.py checklist --repo <repo>`:
   `00-overview.md` has a row per skill and per applicability tag
   (`applies` / `n/a`; an `n/a` exempts the rules behind it), the tag rows
   already marked from their Detect commands' output, and each topic gets
   its own file with one row per rule;
2. marks every rule `pass`, `fix` (with a severity judged for this repo),
   `review` (a question for the user) or `n/a`, each with evidence —
   several agents can split the work by topic file;
3. finishes only when `tools/rules.py checklist --verify` exits 0, which
   also records each rule's status outside the repository, then prints one
   report;
4. walks the `fix` rows in severity order, asking before each fix. It never
   autofixes, never deletes or moves files, and never runs builds or `docker`.

## Install

- Claude Code: `/plugin marketplace add allada-homelab/agent-harness-marketplace`
  then `/plugin install best-practices@agent-harness-marketplace`
- pi: install the marketplace package; the skills are globbed in by the root
  manifest.
- dsh: add the bundle; the harness's skills bridge discovers the skills.

## Authoring

The library is designed to grow one domain at a time. From this directory:

```bash
tools/new-skill.sh <domain>                                   # scaffolds skills/<domain>-best-practices/
tools/rules.py new <skill> <topic> <PREFIX> <slug> "Title"    # writes the next rule file as a stub
tools/rules.py render                                         # topic index.md files, root index.md, SKILL.md finding-rules blocks
tools/rules.py lint                                           # filenames, IDs, frontmatter, tags, four-part body, dead links
tools/rules.py quotes [<skill>...]                            # each Source: quote still appears at its URL (network)
tools/rules.py results                                        # each rule's statuses across recorded audits (which rules never apply)
tools/rules.py stamp <file>... --by <actor> [--changed] ...   # provenance: generated / verified / sources, with the real time
```

The format is [`CONVENTIONS.md`](CONVENTIONS.md), mirrored as the
`meta-best-practices` skill so the agent follows the same conventions when it
writes rules in-session. `tests/activation-examples.md` freezes which queries
each skill should and should not activate on. The marketplace CI gate
`bin/check.sh` runs `tools/rules.py render --check` and `tools/rules.py lint`,
alongside `bin/lint-skills.py` for the portable skill contract.

Active rule prefixes are listed per topic in the generated [`index.md`](index.md); check
it before picking a new one. `SKILL` is retired (published only in
best-practices 0.5.0); do not reuse its numbers. `FE` is reserved for a future
`frontend-best-practices`.

## Provenance

A port of the `best-practices` plugin (version 0.6.0) from the maintainer's
private `allada-homelab/skills-marketplace` (MIT). What changed to make it
portable and publishable:

- `commands/containers-audit.md` became the `containers-audit` skill
  (`user-invocable`, `argument-hint`); its `allowed-tools` restriction is now
  prose in the body, tool names (`Glob`, `Edit`, `AskUserQuestion`) became
  harness-neutral wording, and the reference files it loads are named by
  their skill-relative path;
- the `HOMELAB-*` rule family and `references/homelab-caching.md` are not
  carried: they wire repositories into LAN-only cache endpoints and name
  private hostnames, which this public repo must not publish. They stay in
  the private upstream;
- four one-line rule summaries in `containers-best-practices` (DOCKER-018,
  DEVC-015, UV-007, UV-009) no longer spell out absolute or home-directory
  paths, and three in `go-best-practices` (GO-016, GO-018, GO-019) no longer
  spell the `./...` package wildcard, because the portable-skill lint reads
  both as asset paths; the exact commands and paths remain in the reference
  entries;
- three placeholder hostnames and one example CIDR in reference entries
  (grpc `security.md`, uv `environments.md` / `python-versions.md`, fastapi
  `deployment.md`) use documentation names and ranges instead of
  `.internal` / RFC1918 spellings;
- same-skill reference links are written `./references/<topic>.md` so the
  marketplace lint verifies they exist; the scaffolding template and
  `new-rule.sh` emit that form;
- "Claude" in the library prose became "the agent" / "the harness";
  `plugins/best-practices/` paths became `modules/best-practices/`.

The rule content, rule IDs and numbering, the four-part entry structure,
the severity scale and mapping table, the audit's steps and approval
discipline, and the authoring tools are unchanged. (On 2026-11-30 the
`containers-audit` skill and its severity table were replaced by
`best-practices-audit`, which covers every rule skill.)

`claude-code-best-practices` (added in 0.6.0, replacing the 0.5.0
`skills-best-practices`) was converted from a `reviewing-agent-config`
skill and its best-practices reference, built from Anthropic's Claude Code
docs (best practices, features overview, skills, plugins), the Agent
Skills authoring guide, the Claude prompting guides, and the Claude blog.
Initial factual claims were verified against those docs at import time; see
each skill's `SKILL.md` for its current last-checked watermark.
Where the reference generalized model-specific advice, the rule now names
the model (PROMPT-007, PROMPT-008, CC-055). Its review procedure became
`references/review.md`. Its companion `updating-agent-practices`
self-refresh skill is not carried, because this library changes through
reviewed, versioned rule edits. On 2026-12-20 the 28 `PROMPT-` rules and
11 `CC-` rules that explained how Claude Code works were retired: that
guidance changes with each release, and the live docs keep it current
(<https://code.claude.com/docs/en/best-practices>,
<https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices>).
The set keeps the rules that judge files a repository contains.
