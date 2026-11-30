# Best-practices library — conventions

This is the canonical format spec for every skill in the
`best-practices` module. Human-readable companion to
[`skills/meta-best-practices/SKILL.md`](skills/meta-best-practices/SKILL.md),
which is the same content shaped for in-session use by the agent.

If you're about to add a new rule, a new reference file, or a new
domain skill, read this first.

---

## Library shape

```
skills/<domain>-best-practices/
├── SKILL.md                      # entry point: description + Start here + Coverage + rule index
├── references/
│   ├── <topic>.md                # detailed rule entries, keyed by rule ID
│   └── ...
└── examples/                     # optional: complete, verified standalone templates
    └── ...
```

- **One skill per domain.** A "domain" is roughly "the body of practice
  for one tool, language, or ecosystem" — `containers`, `uv`,
  `python`, `fastapi`, `go`, `grpc`, `databases`, `repo`. Cross-domain
  content lives in whichever domain it leans toward, with markdown
  cross-links the other way.
- **`SKILL.md` is lean.** It carries the YAML frontmatter, a top-50
  `## Start here` directive, a short "when to apply" and `## Coverage`
  section, an optional `## Applicability` table and `Last checked`
  provenance line, and the **rule index** — a flat list of rule IDs with
  one-line summaries. No long-form prose.
- **`references/` carries the detail.** Each reference file holds a
  set of related rule entries in the canonical four-part shape (below).
  Reference files are read on-demand, not eagerly.
- **`examples/` is optional.** Skills whose rules compose into full
  starter files (like `containers-best-practices`) may ship complete,
  verified standalone templates under `./examples/`.

## Rule IDs

Format: `<PREFIX>-<NNN>` where `<PREFIX>` is an uppercase
domain-or-topic tag and `<NNN>` is a zero-padded sequence number.

```
DOCKER-001          # containers, Dockerfile-authoring topic
COMPOSE-014         # containers, compose topic
SEC-019             # containers, security-and-build topic
UVP-010             # uv-best-practices, project-shape topic
PY-022              # python-best-practices, linting topic
REPO-019            # repo-best-practices, github-actions topic
FE-040              # frontend-best-practices (reserved), a11y topic
```

### Rules for the prefix

- Uppercase letters only, 2–7 chars.
- **Single-prefix, multi-file topic layout is the standard.** Most
  domain skills use one prefix spread across multiple topic files (for
  example `PY-*` across `project-layout.md`, `typing.md`, `linting.md`,
  `testing.md`, `async.md`, `logging.md`, `packaging.md`; similarly
  `UVP-*`, `GO-*`, `GRPC-*`, `QPKG-*`, `REPO-*`).
- Multi-prefix skills are also fine when a skill covers clearly
  separated sub-domains or tool families (`containers-best-practices`
  uses `DOCKER`, `DEVC`, `COMPOSE`, `BUILDX`, `SEC`, `UV`, `GOC`,
  `NODE`, `RUST`; `databases-best-practices` uses `SQLITE`, `PG`;
  `claude-code-best-practices` uses `CC`, `PROMPT`).
- A new skill picks one or more new prefixes; check the generated
  [`INDEX.md`](INDEX.md) and [`README.md`](README.md) (for retired /
  reserved prefixes) first. Don't reuse a prefix that already exists in
  another skill — `tools/lint.sh` warns on cross-skill prefix
  collisions.

### Rules for the number

- Zero-padded to 3 digits (`001` not `1`). Allows up to 999 rules per
  prefix before you have to grow to 4 digits.
- Sequential within a prefix. Gaps are allowed (retired rules) but
  reuse is not — once `DOCKER-010` is published, never resurrect that
  number with a different rule.
- Number assignment is first-come-first-served. The lint script
  enforces uniqueness within a skill.

### Retiring or consolidating a rule

When a rule is retired or folded into another rule, remove its index
bullet from `SKILL.md` and leave a tombstone under a `### Retired rule IDs`
heading at the bottom of its reference file with an HTML anchor so
inbound links stay meaningful and the ID is visibly never reused:

```markdown
---

### Retired rule IDs

- <a id="docker-010"></a>**`DOCKER-010`** — Retired; consolidated into [SEC-006](./security-build.md#sec-006--use-buildkit-secret-mounts-for-build-time-credentials). Number is intentionally left unused per `CONVENTIONS.md`.
```

## Severity scale

Every rule has an implicit severity used in audit / scan tooling and
in the discussion when the agent proposes fixes. The scale is:

| Severity | Meaning |
|---|---|
| **high** | Active security risk, real data-loss risk, or silently-broken behavior that ships to production. |
| **medium** | Bloat, cache misbehavior, observable performance regression, or a likely-but-not-certain failure mode. |
| **low** | Quality-of-life, readability, or hygienic — the project keeps working without fixing it, but it's a real improvement. |
| **needs-judgment** | Rule may or may not apply depending on context the agent can't determine from the file alone. Surface as a question, not a finding. |

Severity is **not** stored in the rule entry itself. It's assigned by
audit skills (like `containers-audit`) based on the rule and the
context. Two reasons:

1. The same rule can be high-severity in production and low-severity
   in a throwaway dev container — context decides.
2. Storing severity in the rule entry creates drift between the rule
   and the audit's severity table.

The audit skill for each domain owns the severity mapping for the
rules in that domain.

## Reference-file rule entry shape

Every rule in `references/*.md` follows this exact four-part
structure:

```markdown
## RULE-NNN — One-line title

**What.** Restate the rule precisely, in one paragraph at most.

**Why.** A concrete failure mode if you violate it — real footgun, not
theory. Cite a CVE, a documented incident, an upstream bug, or a
named consequence ("the cache is silently wiped after every install").

**How.** A minimal correct snippet. Real code that compiles and runs,
not pseudocode. If multiple correct approaches exist, show the
simplest one and mention alternatives in prose.

**When NOT to apply.** Exceptions and trade-offs. Always include this
section. If a rule has no real exceptions, write "Never. <reason>."
explicitly rather than omitting the section.
```

Notes:

- **Heading is exactly two `#`s.** This is what the lint script
  matches when verifying that every `SKILL.md` rule index entry has a
  corresponding reference entry.
- **`What/Why/How/When NOT to apply` are bold-prefixed paragraphs**,
  not subheadings. Subheadings would inflate the markdown TOC for
  little gain. `tools/lint.sh` enforces that all four markers appear
  under every `## RULE-NNN` heading.
- **No "TODO" or "WIP" markers in published rules.** A rule that's
  not ready stays in draft until it is. Stubs are fine in
  `references/*.md` when scaffolding a new skill, but they should be
  whole-file stubs ("This reference file is a stub; rules forthcoming")
  rather than half-written rule entries.

## Version floors (`Requires.`)

A rule whose **How** only works from some version on carries one
extra line directly under its heading, before **What.**, and repeats
it at the end of its `SKILL.md` index line:

```markdown
## PY-081 — Use `TypedDict(closed=True)` for strict JSON shapes

**Requires.** python>=3.15
```

```markdown
- **PY-081** — Use `TypedDict(closed=True)` / `extra_items=` for strict JSON shapes. _(requires python>=3.15)_
```

Syntax: `<component>>=<version>` terms, each optionally followed by
` (preview)` or ` (preview: <feature>)` for a feature behind a preview
or experimental flag. `, ` joins terms that are all required; ` or `
joins alternatives — e.g. `uv>=0.13 (preview: check-command), python>=3.12`
or `python>=3.13 or typing-extensions>=4.10`. Components are
lowercase names (`python`, `go`, `sqlite`, `postgres`, `uv`, `ruff`,
`pytest`, `fastapi`, `starlette`, `compose`, `buildx`, `buildkit`,
`dockerfile`, `claude-code`, `gh-actions-lock`, `grpc-go`).

Add one when:

- a **runtime** floor (`python`, `go`, `postgres`) is newer than the
  oldest release upstream still supports (`sqlite`, which has no
  support window: newer than the system library of the oldest
  still-supported Ubuntu LTS and Debian stable);
- a **tool or library** feature was added in the last 12 months or in
  the current major line (skip floors every supported install
  already meets);
- the feature is **preview or experimental** — always, with the
  `(preview…)` suffix.

Not when the rule only mentions a version in passing but its advice
holds below it. An agent applying a tagged rule compares the floor
with the project's own (`requires-python`, `go.mod`'s `go` directive,
the pinned tool) and, below it, reports that the rule does not apply.

## Applicability (`when:`)

A skill may define an **applicability vocabulary**: a closed set of
tags, each saying which repositories a rule matters for and how to
detect them. The vocabulary is a `## Applicability` table in the
skill's `SKILL.md`, one row per tag:

```markdown
| Tag | Applies when | Detect |
|---|---|---|
| `workspace` | The repo is a uv workspace | `git grep -q '^\[tool\.uv\.workspace\]' -- pyproject.toml` |
```

Prefer `git grep` / `git ls-files` over raw recursive `grep -r .` in
`Detect` commands so untracked artifacts (`.venv/`, `node_modules/`,
`target/`) are never scanned.

A rule that matters only for some repositories ends its index line
with `_(when: <tag>)_`, **before** any `_(requires …)_` suffix. A rule
with no `when:` suffix applies to every project in the domain. The
tag lives only on the index line, because filtering is what it is
for: an audit runs the detect commands once, then reads only the
rules whose tag matched, plus every untagged rule.

```markdown
- **UVP-007** — Workspace inter-member deps need both … _(when: workspace)_
```

Skills with separable repo shapes (`containers-best-practices`,
`python-best-practices`, `uv-best-practices`, and others) define an
`## Applicability` table. A skill without one has no tags, and
`tools/lint.sh` rejects any `when:` suffix in it.

## `SKILL.md` shape

Every domain skill's `SKILL.md` follows this skeleton:

```markdown
---
name: <domain>-best-practices
description: <third-person sentence with strong trigger keywords. Mention the file types, tools, and prompts that should activate this skill.>
user-invocable: false
---

# <Domain> best practices

A curated rule set for <one-sentence scope>. Each rule has a stable
ID and a one-line summary. Full **What / Why / How / When-not-to-apply**
entries live in `references/`.

## Start here — read `./references/`, not just the rule index

The rule index below is a **map, not the full guidance** — one-line
summaries omit critical flags, caveats, and exceptions.

1. Scan the relevant section(s) below for rule IDs that apply.
2. For each rule you intend to apply or flag, open the corresponding
   `./references/` file and read the full **What / Why / How / When
   NOT to apply** entry — never guess flags or exceptions from the
   one-line summary alone.
3. Cite the stable rule ID when explaining a change.

## When to apply this skill

Activate when any of these are true:

- <Specific trigger 1 — file types, tool names, prompts>
- <Specific trigger 2>

## Coverage

Topics the rule index covers, for matching against the task at hand:

- **<Topic 1>** — <key subtopics covered>
- **<Topic 2>** — <key subtopics covered>

## Applicability

<!-- Optional: include when rules split across repo shapes. -->

Rules were last checked on YYYY-MM-DD against <upstream tool/doc
versions> by the `rules-sweep` command in `best-practices-maintainer`.

## Rules — <Topic 1>

See [`references/<topic1>.md`](./references/<topic1>.md).

- **PREFIX-001** — One-line summary.
- **PREFIX-002** — One-line summary.

## Rules — <Topic 2>

See [`references/<topic2>.md`](./references/<topic2>.md).

- **PREFIX-010** — One-line summary.
```

Key details:

- **`user-invocable: false`** is the default for background knowledge
  skills so they auto-activate without cluttering the slash-command
  menu. Set `user-invocable: true` together with `argument-hint:` only
  for dual-mode interactive skills (like `qpkg-best-practices`) or
  dedicated `*-audit` skills (like `containers-audit`).
- **`## Start here` belongs in the top 50 lines** (right after the
  intro paragraph). When a skill also ships `./examples/`, reference
  both `./examples/` and `./references/` there.
- **`Last checked` provenance line** (optional) records the date and
  upstream versions/commits last verified so future `rules-sweep` runs
  know where to start.
- **The `description:` field** is the most load-bearing thing in the
  file — it's what the harness matches against user prompts to decide
  whether to activate the skill. See "Description-field rules" below.

## Description-field rules

Skills auto-activate based on a fuzzy match between the user's
current context and the skill's `description:` field. A bad
description means the skill silently never triggers; a too-broad
description means it fires on unrelated prompts.

Rules:

1. **Third person.** "Use when …" / "Activate on …" — never "I",
   "you", "This skill", or "This plugin".
2. **Lead with concrete triggers.** File types, tool names, command
   names — things that literally appear in the user's prompt or the
   files the agent is reading. Avoid vague descriptors ("modern", "best
   practices for code quality").
3. **Mention the rule prefixes.** Helps the agent reach for the right
   skill when the user mentions a specific rule ID.
4. **Be specific about scope.** If the skill is "uv as a Python
   project tool," say so — "uv usage outside of containers." That
   distinguishes it from the container-uv content.
5. **No marketing language.** "comprehensive", "ultimate", "essential"
   are noise. Trigger keywords are signal.
6. **Length bounds.** Stay under 1024 characters (`bin/lint-skills.py`
   hard failure) and at least 80 characters (`tools/lint.sh` warning).

Good description (containers):

> Use when working with Dockerfiles, compose.yml, buildx, or
> devcontainer.json. Covers DOCKER-, COMPOSE-, DEVC-, BUILDX-, SEC-,
> UV-, GOC-, NODE-, RUST- rule families …

Bad description:

> Comprehensive best practices for modern containerization workflows.

The first will fire when a user pastes a Dockerfile or asks about
compose. The second will fire on… nothing in particular.

## Adding a new rule

```bash
# from the module root (modules/best-practices/)
tools/new-rule.sh <domain> <RULE-ID> "title of the rule" [topic-file]

# single-file / default topic (defaults to lowercased prefix: py.md)
tools/new-rule.sh python PY-001 "src/ layout vs flat layout"

# multi-file single-prefix skill (explicit topic file, with or without .md)
tools/new-rule.sh repo REPO-019 "Pin GitHub Actions by commit SHA" github-actions
```

What `new-rule.sh` does:

- Derives `references/<topic>.md` from the optional 4th argument
  (`[topic-file]`), or falls back to the lowercased rule prefix when
  omitted, and appends a four-part stub (creating the file if needed).
- If `SKILL.md` already links to `references/<topic>.md`, appends the
  one-line bullet to the end of `SKILL.md` and prints a reminder to
  move it into the right `## Rules` section; otherwise creates a new
  `## Rules` section at the bottom of `SKILL.md`.

Fill in the four sections (`What / Why / How / When NOT to apply`),
then run `tools/render-index.sh && tools/lint.sh`.

## Adding a new domain skill

```bash
# from the module root
tools/new-skill.sh <domain>
```

Creates `skills/<domain>-best-practices/{SKILL.md, references/}` from
`tools/templates/SKILL.md.tmpl`. Edit the `description:`, "When to
apply", `## Coverage`, optional `## Applicability`, and rule-index
sections.

## Cross-skill references

Use plain relative markdown links. Depth depends on where the link
lives:

- **From `references/*.md`** (two parent hops up to `skills/`):

  ```markdown
  See [UVP-040](../../uv-best-practices/references/tools.md#uvp-040)
  in `uv-best-practices` for the project-level rule.
  ```

- **From `SKILL.md`** (one parent hop up to `skills/`):

  ```markdown
  See [`UV-007`](../containers-best-practices/references/uv-python.md#uv-007)
  in `containers-best-practices` for the container-side equivalent.
  ```

- **Same-skill assets from `SKILL.md`**: always prefix with `./`
  (e.g. `./references/<topic>.md`, `./examples/README.md`) so the
  marketplace lint verifies they exist.

`tools/lint.sh` verifies that every relative link path resolves (it
does not check markdown fragment anchors).

## What the lint scripts enforce

Run `tools/lint.sh` from the module root (and `bin/check.sh` from the
repo root).

### Library lint (`tools/lint.sh`)

Exits non-zero on:

1. **Rule ID format violation** — anything not matching `^[A-Z]{2,7}-[0-9]{3,}$`.
2. **Rule ID collision within a skill** — two `## RULE-001` headers under the same skill. (Cross-skill rule-ID and prefix collisions emit warnings and exit 0.)
3. **Orphaned rule entry** — a `## RULE-NNN` header in `references/*.md` without a matching `- **RULE-NNN**` bullet in the parent `SKILL.md` rule index.
4. **Missing rule entry** — a rule ID in the `SKILL.md` rule index with no matching `## RULE-NNN` header in `references/*.md` (or a missing `references/` directory).
5. **Dead local link** — a `[...](...)` relative link pointing to a path that doesn't exist.
6. **Frontmatter format** — missing YAML frontmatter (`---`), `name:` not matching the skill's directory name, or missing `description:` are hard failures. Heuristic checks on `description:` (starting with first/second person `"I"`, `"You"`, `"This skill"`, `"This plugin"`, or length under 80 chars) emit warnings (`warn`, exit 0).
7. **`Requires.` syntax** — a `**Requires.**` line that doesn't match the grammar in "Version floors", or one that isn't directly under its rule heading.
8. **`Requires.` agreement** — a rule's `SKILL.md` index suffix `_(requires …)_` and its reference `**Requires.**` line differ, or only one of them exists.
9. **Applicability tags & suffix order** — an index suffix `_(when: <tag>)_` whose tag is not a row of the skill's `## Applicability` table, or a line that places `_(requires …)_` before `_(when: …)_`.
10. **Four-part rule body** — a `## RULE-NNN` entry in `references/*.md` missing any of `**What.**`, `**Why.**`, `**How.**`, or `**When NOT to apply.**`.

### Marketplace portable-skill lint (`bin/lint-skills.py`)

Enforced as hard failures by `bin/check.sh` (which runs the
`render-index.sh` drift check, `tools/lint.sh`, and
`bin/lint-skills.py` together):

- `name:` must be kebab-case and match the skill's directory name.
- `description:` must be present and `<= 1024` characters.
- Only portable frontmatter keys are allowed (Claude-only keys such as
  `allowed-tools`, `model`, `hooks`, or `context` are rejected unless
  scoped with `harness: [claude]` or unlocked by portable
  `context: fork`).
- No absolute OS or home-directory paths (`~`, `/home/...`,
  `/Users/...`, `/usr/...`, `/opt/...`, `/etc/...`), no `${CLAUDE_*}`
  tokens, and no bang-backtick dynamic commands in `SKILL.md` bodies.
- Every `./...` and `../...` path in `SKILL.md` (including inside
  fenced code blocks) must resolve to an existing path inside the
  module.

## What `tools/render-index.sh` produces

`tools/render-index.sh` updates two generated outputs:

1. **`INDEX.md`** at the module root — a flat table of every rule
   across every skill, with anchor links into the reference files.
2. **Reference-file `**Contents:**` blocks** — for every
   `references/*.md` file over 100 lines with more than one `## `
   heading, rewrites the generated `**Contents:**` list between
   `<!-- toc: generated by tools/render-index.sh -->` and
   `<!-- /toc -->` directly under the H1. Never edit the generated TOC
   by hand, and never maintain a separate manual `## Contents`
   section.

Re-run after adding, renaming, or removing rules:

```bash
tools/render-index.sh
git add INDEX.md skills/*/references/*.md
```

Both `INDEX.md` and the generated TOC blocks are checked in and
verified for drift by `bin/check.sh`.
