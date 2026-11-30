---
name: meta-best-practices
description: Use when adding, editing, or reviewing rules in the best-practices library — covers rule-ID format (PREFIX-NNN), severity scale, four-part What/Why/How/When-NOT-to-apply entries, Requires. version floors, ## Applicability tags, SKILL.md shape, description-field rules, portable-skill lint rules, and authoring scripts. Activate on phrases like "best practices format", "add a rule", "rule format", "severity scale", "new domain skill", or when generating content for any *-best-practices skill.
user-invocable: false
---

# Library format spec

The best-practices library is a collection of domain skills
(`containers-best-practices`, `uv-best-practices`,
`python-best-practices`, ...). All skills follow one format. This
skill is the format spec — when the agent is about to add a rule, write a
new skill, or refactor the library, read these rules first to keep
output consistent.

The human-readable companion is
[`CONVENTIONS.md`](../../CONVENTIONS.md) at the module root. The two
files cover the same ground; this one is shaped for in-session use.

## When to apply this skill

Activate when any of these are true:

- About to add a new rule to an existing `*-best-practices` skill.
- About to create a new domain skill in the library.
- Editing a `SKILL.md` description field (most load-bearing thing).
- Reviewing a PR that touches `modules/best-practices/`.
- The user asks about rule format, severity scale, `Requires.`, `## Applicability`, or library conventions.

## Library shape

```
modules/best-practices/
├── CONVENTIONS.md                  # human spec (mirrors this skill)
├── INDEX.md                        # generated cross-skill rule index
├── skills/<domain>-best-practices/
│   ├── SKILL.md                    # entry point: description + Start here + Coverage + rule index
│   ├── references/                 # detail, keyed by rule ID
│   │   ├── <topic>.md
│   │   └── ...
│   └── examples/                   # optional: complete, verified standalone templates
├── tools/                          # authoring scripts (see "Adding content")
└── tests/activation-examples.md    # "this query should activate this skill"
```

One skill per domain. One reference file per topic within a domain.
Skills whose rules compose into full starter files (like
`containers-best-practices`) may also ship verified templates in an
`examples/` directory alongside `references/`.

## Rule IDs

Format: **`<PREFIX>-<NNN>`** where prefix is 2–7 uppercase letters and
NNN is zero-padded to at least 3 digits.

The prefixes in use are the ones in the generated `INDEX.md` at the
module root; check it before picking a new one, since a hand-kept list
here drifts. The module README records retired (`SKILL`) and reserved
(`FE`) prefixes, which are never reused either.

Rules:

- **Single-prefix, multi-file topic layout is the standard.** Most
  domain skills use one prefix spread across topic files (`PY-*` across
  `project-layout.md`, `typing.md`, `linting.md`, ...; similarly
  `UVP-*`, `GO-*`, `GRPC-*`, `QPKG-*`, `REPO-*`). Multi-prefix skills
  (`containers-best-practices`, `fastapi-best-practices`,
  `databases-best-practices`, `claude-code-best-practices`) are fine
  when sub-domains are clearly distinct.
- New skills introduce new prefixes. **Never re-use a prefix
  that's already in another skill in the library** — `tools/lint.sh`
  emits a cross-skill prefix collision warning.
- Number assignment is first-come-first-served. Gaps are allowed
  (for retired rules). **Never reuse a published number** with a
  different rule, even after deletion.
- When retiring or consolidating a rule, remove its `SKILL.md` bullet
  and leave an HTML-anchored tombstone under `### Retired rule IDs` at
  the bottom of its reference file:

```markdown
---

### Retired rule IDs

- <a id="docker-010"></a>**`DOCKER-010`** — Retired; consolidated into [SEC-006](security-build.md#sec-006). Number is intentionally left unused per `CONVENTIONS.md`.
```

(In a real reference file, prefix same-directory links with `./`.)

## Severity (assigned by audits, not stored in the rule)

The scale: **high / medium / low / needs-judgment**. Where each
sits:

- **high** — active security risk, data-loss risk, or silently
  broken behavior that ships to production. Example: `SEC-013` —
  `.git/` in image leaks history.
- **medium** — bloat, cache misbehavior, observable performance
  regression, or likely-but-not-certain failure. Example:
  `DOCKER-019` — `apt-get update` and `install` in separate `RUN`s.
- **low** — quality-of-life, readability, hygiene. The project
  works without fixing it. Example: `DOCKER-023` — missing OCI
  labels.
- **needs-judgment** — rule may or may not apply depending on
  context the file alone can't determine. Surface as a question,
  not a finding.

**Severity is NOT in the rule body.** It's owned by the audit command
for the domain (e.g. the `containers-audit` skill decides severity for
`DOCKER-*` rules). The same rule can be high-severity in production
and low-severity in a throwaway dev container — context decides.

## Reference-file rule entry shape

Every rule in `references/*.md` is exactly this four-part structure:

```markdown
## RULE-NNN — One-line title

**What.** Restate the rule precisely, in one paragraph at most.

**Why.** A concrete failure mode if you violate it — real footgun, not
theory. Cite a CVE, documented incident, upstream bug, or named
consequence.

**How.** A minimal correct snippet. Real code that compiles and
runs, not pseudocode. If multiple correct approaches exist, show the
simplest one; mention alternatives in prose.

**When NOT to apply.** Exceptions and trade-offs. Always include
this section. If a rule has no real exceptions, write "Never.
<reason>." explicitly rather than omitting the section.
```

Strict requirements:

- **Heading is exactly `## RULE-NNN — title`** (two hashes, rule ID,
  em dash, title). This is what `lint.sh` matches.
- **What/Why/How/When NOT to apply are bold-prefixed paragraphs**,
  not subheadings. `tools/lint.sh` fails if any of the four markers
  is missing under a `## RULE-NNN` heading.
- **Don't omit "When NOT to apply".** Even "Never" rules state a
  concrete reason explicitly (not a bare `Never.`).
- **No TODO/WIP markers in committed rules.** Stubs at the
  whole-file level are fine while scaffolding a new skill; half-
  written rule entries are not.

## Version floors (`Requires.`)

A rule whose **How** only works from some version on carries one
extra line, directly under the heading and before **What.**:

```markdown
## PY-081 — Use `TypedDict(closed=True)` for strict JSON shapes

**Requires.** python>=3.15

**What.** ...
```

The same text is repeated at the end of the rule's `SKILL.md` index
line, so a reader scanning the index sees the floor without opening
the reference:

```markdown
- **PY-081** — Use `TypedDict(closed=True)` / `extra_items=` for strict JSON shapes. _(requires python>=3.15)_
```

Syntax: one or more terms, each `<component>>=<version>`, optionally
followed by ` (preview)` or ` (preview: <feature>)` when the feature
is behind a preview or experimental flag. `, ` joins terms that are
all required; ` or ` joins alternatives (a stdlib floor or its
backport: `python>=3.13 or typing-extensions>=4.10`). Components are
lowercase names (`python`, `go`, `sqlite`, `postgres`, `uv`, `ruff`,
`pytest`, `fastapi`, `starlette`, `compose`, `buildx`, `buildkit`,
`dockerfile`, `claude-code`, `gh-actions-lock`, `grpc-go`). Example:
`uv>=0.13 (preview: check-command), python>=3.12`.

When to add one:

- **Runtimes** (`python`, `go`, `postgres`): when the floor is newer
  than the oldest release upstream still supports. A project may
  legitimately run that oldest release, and the rule would break it.
  `sqlite` has no support window, so compare with the system library
  the oldest still-supported Ubuntu LTS and Debian stable ship.
- **Tools and libraries**: when the rule depends on a feature added
  in the last 12 months or in the current major line. Skip floors
  every supported install already meets (BuildKit secret mounts,
  `go.sum`).
- **Preview or experimental features**: always, with the
  `(preview…)` suffix. They can change or vanish in any release.
- **Not** when a rule only mentions a version in passing ("on 3.14+
  this is no longer needed") but its advice holds below it.

An agent applying a tagged rule compares the floor with the
project's own (`requires-python`, the `go` directive in `go.mod`, the
pinned tool version). Below the floor, the rule does not apply; say
so instead of applying it. Keep the version-specific caveats in
**When NOT to apply**, too.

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

Prefer `git grep` / `git ls-files` over raw `grep -r .` in `Detect`
commands so untracked directories (`.venv/`, `node_modules/`,
`target/`) are not scanned.

A rule that matters only for some repositories ends its index line
with `_(when: <tag>)_`, **before** any `_(requires …)_` suffix
(`tools/lint.sh` enforces this ordering). A rule with no `when:`
suffix applies to every project in the domain. The tag lives only on
the index line, because filtering is what it is for: an audit runs
the detect commands once, then reads only the rules whose tag
matched, plus every untagged rule.

```markdown
- **UVP-007** — Workspace inter-member deps need both … _(when: workspace)_
```

Skills with separable repo shapes (`containers-best-practices`,
`python-best-practices`, `uv-best-practices`, and others) define an
`## Applicability` table. A skill without one has no tags, and
`tools/lint.sh` rejects any `when:` suffix in it.

## SKILL.md shape

```markdown
---
name: <domain>-best-practices
description: <see "description field rules" below>
user-invocable: false
---

# <Domain> best practices

A curated rule set for <one-sentence scope>. Each rule has a stable
ID and a one-line summary. Full **What / Why / How / When-not-to-apply**
entries live in `references/`.

## Start here — read `references/`, not just the rule index

The rule index below is a **map, not the full guidance** — one-line
summaries omit critical flags, caveats, and exceptions.

1. Scan the relevant section(s) below for rule IDs that apply.
2. For each rule, open the corresponding `references/` file and read
   the full **What / Why / How / When NOT to apply** entry — never
   guess flags or exceptions from the one-line summary alone.
3. Cite the stable rule ID when explaining a change.

## When to apply this skill

Activate when any of these are true:

- <specific trigger 1>
- <specific trigger 2>

## Coverage

Topics the rule index covers, for matching against the task at hand:

- **<Topic 1>** — <key subtopics covered>

## Applicability

<!-- Optional: include when rules split across repo shapes. -->

Rules were last checked on YYYY-MM-DD against <upstream versions> by
the `rules-sweep` command in `best-practices-maintainer`.

## Rules — <Topic 1>

See [`references/<topic1>.md`](./<references-dir>/<topic1>.md).
<!-- In a real skill, replace `<references-dir>` with `references` so the link carries a `./` prefix verified by bin/lint-skills.py. -->

- **PREFIX-001** — One-line summary.
- **PREFIX-002** — One-line summary.
```

Conventions for `SKILL.md`:

- **Set `user-invocable: false`** on background knowledge skills so
  they auto-activate without cluttering the slash-command menu. Use
  `user-invocable: true` + `argument-hint:` only for dual-mode
  interactive skills (like `qpkg-best-practices`) or dedicated
  `*-audit` skills (like `containers-audit`).
- **Put `## Start here` in the top 50 lines**, right after the intro
  paragraph (and mention `examples/` there too when the skill ships
  standalone templates).
- **Keep `SKILL.md` lean.** Detail lives in `references/`; the agent
  loads `references/<topic>.md` on-demand when applying a rule.
- **Record a `Last checked` provenance line** (date + upstream
  versions/commits) when a skill is swept so future `rules-sweep`
  runs know where to start.

## Description-field rules

The `description:` field is what the harness matches against the user's
current context to decide whether to activate the skill. Bad
description = skill never fires; broad description = fires on
unrelated prompts.

1. **Lead with "Use when …".** The library's descriptions open with a
   "Use when …" trigger clause. Never write "I", "you", "This skill",
   or "This plugin". This satisfies the third-person rule in
   `claude-code-best-practices` (CC-032), because it addresses the
   harness rather than the user.
2. **Lead with concrete triggers.** File types, tool names, command
   names — things that literally appear in prompts or files in
   context.
3. **Mention rule prefixes** so prompts referencing a specific ID
   route here.
4. **Be specific about scope.** "uv as a Python project tool" beats
   "Python best practices" if both might match.
5. **No marketing language.** "comprehensive", "ultimate",
   "essential" are noise. Trigger keywords are signal.
6. **Stay within length bounds.** `<= 1024` chars (`bin/lint-skills.py`
   hard fail) and `>= 80` chars (`tools/lint.sh` warning).

Good:

> Use when working with Dockerfiles, compose.yml, buildx, or dev
> containers. Covers DOCKER-, COMPOSE-, DEVC-, BUILDX-, SEC-, UV-,
> GOC-, NODE-, RUST- rule families.

Bad:

> Comprehensive best practices for modern containerization
> workflows.

## Adding content

Always use the tools. They enforce the format mechanically.

### New domain skill

```bash
cd modules/best-practices
tools/new-skill.sh python    # creates skills/python-best-practices/
```

Then edit `skills/python-best-practices/SKILL.md`:

- Replace `__FILL IN__` markers in the description and `## Coverage`.
- Write the "When to apply" section (and optional `## Applicability`).
- Add `## Rules — <Topic>` sections as you add rules.

### New rule

```bash
# default topic file = lowercased prefix (references/py.md)
tools/new-rule.sh python PY-001 "src/ layout vs flat layout"

# explicit topic file for multi-file single-prefix skills (with or without .md)
tools/new-rule.sh repo REPO-019 "Pin GitHub Actions by commit SHA" github-actions
```

This:

- Appends a four-part stub to `references/<topic>.md` (creating it if
  needed), where `<topic>` is the optional 4th argument or the
  lowercased prefix.
- Adds a one-liner to `SKILL.md`: if a section referencing
  `references/<topic>.md` already exists, appends the bullet to the
  end of `SKILL.md` with a note to move it under the right `## Rules`
  section; otherwise creates a new `## Rules` section at the bottom.

Then edit the four sections (What / Why / How / When NOT to apply)
following the structure above.

### After adding rules

Always run:

```bash
tools/render-index.sh   # regenerate INDEX.md and reference-file Contents
tools/lint.sh           # verify library rules before committing
```

`render-index.sh` also rewrites the generated `**Contents:**` list
between `<!-- toc: generated by tools/render-index.sh -->` and
`<!-- /toc -->` at the top of every reference file over 100 lines
with more than one `## ` heading; never edit it by hand and never
keep a separate manual `## Contents` section.

## Cross-skill references

Use plain relative markdown links. Depth depends on the source file:

- **From `SKILL.md`** — one `../` hop up to `skills/`:

```markdown
See [`UV-007`](../containers-best-practices/references/uv-python.md#uv-007)
in `containers-best-practices` for the container-side equivalent.
```

- **From `references/*.md`** — two `../` hops up to `skills/` (e.g.
  reaching `uv-best-practices/references/tools.md#uvp-040` from
  another skill's reference file).
- **Same-skill assets from `SKILL.md`** — always prefix with `./` so
  the marketplace's `bin/lint-skills.py` verifies them too.

`tools/lint.sh` checks that every linked path exists; it does **not**
check that the fragment anchor resolves (anchors are case-folded and
hyphen-normalized in GitHub-flavored markdown).

## What lint enforces

### Library lint (`tools/lint.sh`)

Exits non-zero on:

1. **Rule ID format** — anything not `^[A-Z]{2,7}-[0-9]{3,}$`.
2. **Rule ID duplication within a skill** — two `## SAME-ID` headers.
3. **Orphaned rule** — `## RULE-NNN` in references without a matching `- **RULE-NNN**` bullet in the `SKILL.md` index.
4. **Missing rule** — entry in `SKILL.md` index without a `## RULE-NNN` header in `references/` (or missing `references/` directory).
5. **Dead link** — local markdown link to a non-existent path.
6. **Frontmatter format** — missing YAML frontmatter (`---`), `name:` not matching the directory name, or missing `description:` are hard failures. First/second-person `description:` (`I`, `You`, `This skill`, `This plugin`) and length `< 80` chars emit warnings (`warn`, exit 0).
7. **`Requires.` syntax** — a `**Requires.**` line that doesn't match the grammar above, or one that isn't directly under its rule heading.
8. **`Requires.` agreement** — a rule's index suffix `_(requires …)_` and its reference `**Requires.**` line differ, or only one of them exists.
9. **Applicability tags & suffix order** — an index suffix `_(when: <tag>)_` whose tag is not a row of the skill's `## Applicability` table, or `_(requires …)_` placed before `_(when: …)_`.
10. **Four-part rule body** — a `## RULE-NNN` heading in `references/*.md` missing any of `**What.**`, `**Why.**`, `**How.**`, or `**When NOT to apply.**`.

Cross-skill rule-ID and prefix collisions emit warnings (not
failures) — the same prefix in two skills is suspicious but allowed
if intentional.

### Marketplace portable-skill lint (`bin/lint-skills.py`)

Run by `bin/check.sh` alongside the `render-index.sh` drift check and
`tools/lint.sh`. Hard failures on every `SKILL.md`:

- `name:` must be kebab-case and match the skill directory.
- `description:` must be present and `<= 1024` chars.
- Portable frontmatter contract: no Claude-only keys (`allowed-tools`,
  `model`, `hooks`, `context`, etc.) unless scoped with
  `harness: [claude]` or unlocked by portable `context: fork`.
- No absolute OS paths or home-directory `~` paths, no `${CLAUDE_*}`
  expansion tokens, and no bang-backtick dynamic commands in the
  `SKILL.md` body.
- Every `./` and `../` path in `SKILL.md` (including inside fenced
  code blocks) must exist inside the module.

## When generating content in-session

The agent should follow this skill's structure exactly when:

- Asked to "add a rule for X".
- Asked to "write a new best-practices skill for Y".
- Editing an existing rule entry.
- Drafting a SKILL.md description.

If unsure about scope (which prefix? which topic file?) ask the user
before writing — the wrong prefix is harder to fix after the rule
ships than asking up front.
