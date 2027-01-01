---
name: meta-best-practices
description: Use when adding, editing, or reviewing rules in the best-practices library — rule files (references/<topic>/<ID>--<slug>.md), PREFIX-NNN IDs, frontmatter (tags, x-bp-when, x-bp-requires), severity, What/Why/How/When-NOT-to-apply bodies, SKILL.md shape, description rules, and tools/rules.py. Activate on "add a rule", "rule format", "severity scale", "new domain skill", or when generating content for any *-best-practices skill.
user-invocable: true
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
- The user asks about rule format, severity scale, `x-bp-requires`, `x-bp-when`, `## Applicability`, or library conventions.

## Library shape

The module root is an [OKF v0.3](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md)
bundle; every rule is one concept file.

```
modules/best-practices/
├── CONVENTIONS.md                  # human spec (mirrors this skill)
├── index.md                        # OKF bundle root: okf_version, then a generated topic list
├── skills/<domain>-best-practices/
│   ├── SKILL.md                    # entry point: description, Finding rules, Coverage, Applicability, Topics
│   ├── references/
│   │   └── <topic>/
│   │       ├── index.md            # H1 + intro by hand; rule list generated below it
│   │       └── <ID>--<slug>.md     # one rule
│   └── examples/                   # optional: complete, verified standalone templates
├── tools/rules.py                  # render, lint, new (see "Adding content")
└── tests/activation-examples.md    # "this query should activate this skill"
```

One skill per domain, one directory per topic, one file per rule. An
agent reads `SKILL.md`, then a topic's `index.md` (every rule's one-line
summary), then only the rule files that apply.

## Rule IDs

Format: **`<PREFIX>-<NNN>`** where prefix is 2–7 uppercase letters and
NNN is zero-padded to at least 3 digits.

The prefixes in use are listed per topic in the generated `index.md` at
the module root; check it before picking a new one. The module README
records retired (`SKILL`) and reserved (`FE`) prefixes, which are never
reused either.

Rules:

- **Single-prefix, multi-topic layout is the standard.** Most domain
  skills use one prefix across topic directories (`PY-*` across
  `project-layout/`, `typing/`, `linting/`, ...; similarly `UVP-*`,
  `GO-*`, `GRPC-*`, `QPKG-*`, `REPO-*`, `SH-*`). Multi-prefix skills
  (`containers-best-practices`, `fastapi-best-practices`,
  `databases-best-practices`, `claude-code-best-practices`) are fine
  when sub-domains are clearly distinct.
- New skills introduce new prefixes. **Never re-use a prefix
  that's already in another skill in the library** — `tools/rules.py
  lint` warns on a cross-skill prefix collision.
- `tools/rules.py new` assigns the next number. Gaps are allowed (for
  retired rules). **Never reuse a published number**; lint fails on an
  ID used by two files.
- **Never delete a rule file.** Retire it in place: keep the filename,
  replace the body, and mark it deprecated:

```markdown
---
type: Best-Practice Rule
title: PY-075 (retired)
description: Retired; consolidated into PY-062.
status: deprecated
superseded_by: PY-062--<slug>.md
---

Retired; consolidated into [PY-062](PY-062--<slug>.md). The ID is never reused.
```

`superseded_by` is a path relative to the retired file (prefix
`../<topic>/` for another topic); omit it when nothing replaces the rule.

- **Correct but not worth the attention? Archive it.** `tools/rules.py archive
  <ID>...` moves the file to `archive/`, where no index, search or audit shows
  it; `unarchive` brings it back. For a rule that helps in new code but is not
  worth an audit finding, set `x-bp-optional: true` instead.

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

**Severity is NOT in the rule**, and no table maps rules to severities.
The `best-practices-audit` skill assigns it per finding, for the
repository being audited: the same rule can be high-severity in
production and low-severity in a throwaway dev container — context
decides.

## Rule file shape

Path: `references/<topic>/<ID>--<slug>.md`. The slug is 2–5 lowercase
kebab-case words naming the subject (`PY-041--blocking-io-in-async.md`),
chosen once and then frozen — the ID is the identity, so a retitled rule
keeps its filename.

```markdown
---
type: Best-Practice Rule
title: One-line title
description: The one-line summary an agent acts on from the topic index — name the flag, key or API and the verdict.
tags: [asyncio, performance]
x-bp-when: asyncio
x-bp-requires: python>=3.11
---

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

- **`type`, `title`, `description` and 1–3 `tags` are required**;
  `x-bp-when`, `x-bp-requires` and `x-bp-optional` only when they apply
  (CONVENTIONS.md's frontmatter table says what each means).
- **Every key on one line** (`tags: [a, b]`, never a block list) so
  `grep '^key: '` finds it; no key twice. Quote a value containing
  `: ` or starting with a backtick.
- **The title lives only in frontmatter.** The body starts at
  `**What.**` — no `## ID — title` heading.
- **What/Why/How/When NOT to apply are bold-prefixed paragraphs**,
  not subheadings. Lint fails if any of the four is missing.
- **Don't omit "When NOT to apply".** Even "Never" rules state a
  concrete reason explicitly (not a bare `Never.`).
- **No TODO/WIP markers in committed rules.** `tools/rules.py new`
  writes `TODO` placeholders that lint rejects until they are filled.
- **Provenance (`generated`, `verified`, `sources`) is written only by
  `tools/rules.py stamp`.** A `verified` event counts while its `at` is
  at or after `generated.at`. After changing a stamped rule's meaning
  by hand, run `tools/rules.py stamp <file> --by human:<you> --changed`
  so it stops reading as verified. `rules-sweep` stamps what it checks.

## Tags

`tags` link rules across skills (`asyncio` finds Python and FastAPI
async rules together; `secrets` finds container, repo and Claude Code
ones). Lowercase kebab-case, 1–3 per rule. Never the rule's own skill
domain or topic — the path already says that. Reuse an existing tag
(`grep -rhoE '^tags: .*' skills/*/references | sort | uniq -c`) before
coining one; lint warns on a tag only one rule uses.

## Version floors (`x-bp-requires`)

A rule whose **How** only works from some version on sets
`x-bp-requires`; the topic index repeats it as `_(requires …)_` after
the summary, so a reader sees the floor without opening the rule.

```yaml
x-bp-requires: python>=3.15
```

Syntax: one or more terms, each `<component>>=<version>`, optionally
followed by ` (preview)` or ` (preview: <feature>)` when the feature
is behind a preview or experimental flag. `, ` joins terms that are
all required; ` or ` joins alternatives (a stdlib floor or its
backport: `python>=3.13 or typing-extensions>=4.10`). Components are
lowercase names (`python`, `go`, `sqlite`, `postgres`, `uv`, `ruff`, `ty`,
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

## Applicability (`x-bp-when`)

A skill may define an **applicability vocabulary**: a closed set of
tags, each saying which repositories a rule matters for and how to
detect them. The vocabulary is a `## Applicability` table in the
skill's `SKILL.md`, one row per tag:

```markdown
| Tag | Applies when | Detect |
|---|---|---|
| `workspace` | The repo is a uv workspace | `git grep -lE '^\[tool\.uv\.workspace\]' -- '*pyproject.toml'` |
```

A `Detect` cell is one shell command in one code span, run from the
repository root. It prints what it matched when the tag applies and
nothing when it does not, so the output is also the audit evidence:
write `git grep -l`, never `grep -q`, and join alternatives with `||`.
Its patterns are plain POSIX: `\b`, `\s` and `\w` match nothing in Apple's
git, so write `(^|[^[:alnum:]_])` and `[[:space:]]`. `rules.py lint`
rejects a cell that breaks any of these rules.

Prefer `git grep` / `git ls-files` over raw `grep -r .` in `Detect`
commands so untracked directories (`.venv/`, `node_modules/`,
`target/`) are not scanned.

A rule that matters only for some repositories sets `x-bp-when: <tag>`;
a rule without it applies to every project in the domain. Each topic
index groups rules under "Applies to every project" and one
"When: `<tag>`" heading per tag, so an audit runs the detect commands
once, then reads the first group plus the groups whose tag matched.

Skills with separable repo shapes (`containers-best-practices`,
`python-best-practices`, `uv-best-practices`, and others) define an
`## Applicability` table. A skill without one has no tags, and lint
rejects any `x-bp-when` in it.

## SKILL.md shape

```markdown
---
name: <domain>-best-practices
description: <see "description field rules" below>
user-invocable: true
---

# <Domain> best practices

A curated rule set for <one-sentence scope>. Each rule has a stable
ID and a one-line summary. Full **What / Why / How / When-not-to-apply**
entries live in `references/`.

## Finding rules

<!-- finding-rules: generated by tools/rules.py render -->
<!-- /finding-rules -->

<anything specific to this skill: examples to read first, adjacent skills>

## When to apply this skill

Activate when any of these are true:

- <specific trigger 1>
- <specific trigger 2>

## Coverage

Topics this skill covers, for matching against the task at hand:

- **<Topic 1>** (`<topic1>/`) — <key subtopics covered>

## Applicability

<!-- Optional: include when rules split across repo shapes. -->

<!-- upstream: generated by tools/rules.py render from upstream.json -->
Rules were last checked on YYYY-MM-DD against <upstream versions>.
<!-- /upstream -->

## Topics

Each topic's `index.md` lists its rules with a one-line summary, grouped by applicability tag.

- [<Topic 1>](references/<topic1>/index.md)
```

Conventions for `SKILL.md`:

- **Set `user-invocable: true`** on every skill, so a user can load any
  rule set by name from the slash-command menu; Claude still
  auto-activates it from the description. Add `argument-hint:` only
  when the skill takes arguments: dual-mode interactive skills (like
  `qpkg-best-practices`) and `best-practices-audit`.
- **Put `## Finding rules` in the top 50 lines**, right after the intro
  paragraph. `tools/rules.py render` fills the block between its markers
  (layout, lookup and search commands with this skill's own example ID
  and tags, the audit procedure); never edit inside it. Put
  skill-specific guidance (examples to read first, adjacent skills)
  after the block.
- **Keep `SKILL.md` lean.** It never lists rules; `## Topics` links each
  topic's `index.md` once (lint fails on an unlinked topic).
- **`upstream.json` records what the rules were last checked against**,
  beside `SKILL.md`: `checked` (the date), `sources` (each with a
  `name`, and for a source to watch a `repo`, an optional `tag_prefix`
  and `checked` as a release such as `1.2`, `0.165+`, or
  `<branch>@<sha>`) and an optional free-text `note`. `rules.py render`
  writes the `Rules were last checked …` paragraph from it, and
  `rules.py pins` lists every watched source whose upstream has moved
  since. A sweep or a hand check updates the file, then runs `render`.
  `rules.py quotes [<skill>...]` fetches each `Source:` URL that ends its
  line (at a line start, mid-sentence or in an indented list item) and
  exits 1 when a `>` quote under it no longer appears there (markup, spacing, an
  ellipsis and a trailing " — <attribution>" are ignored); it needs the
  network, so `bin/check.sh` does not run it.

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
   hard fail) and `>= 80` chars (`tools/rules.py lint` warning).
7. **Keep it valid YAML.** Quote the value or avoid `: ` in it.

Good:

> Use when working with Dockerfiles, compose.yml, buildx, or dev
> containers. Covers DOCKER-, COMPOSE-, DEVC-, BUILDX-, SEC-, UV-,
> GOC-, NODE-, RUST- rule families.

Bad:

> Comprehensive best practices for modern containerization
> workflows.

## Adding content

Always use the tools. They enforce the format mechanically. Run them
from `modules/best-practices/`; `uv run --script` installs PyYAML on
first use.

### New domain skill

```bash
tools/new-skill.sh python    # creates skills/python-best-practices/
```

Then edit `skills/python-best-practices/SKILL.md`: replace the
`__FILL IN__` markers in the description and `## Coverage`, write the
"When to apply" section (and optional `## Applicability`), and list each
topic under `## Topics` as you add it.

### New rule

```bash
tools/rules.py new <skill> <topic> <PREFIX> <slug> "title"
tools/rules.py new repo-best-practices github-actions REPO pin-actions-by-sha "Pin GitHub Actions by commit SHA"
```

This writes `references/<topic>/<PREFIX>-<next>--<slug>.md` with the
frontmatter and four-part body as `TODO` placeholders (creating the
topic directory if needed). Fill in `description`, `tags`, any
`x-bp-when` / `x-bp-requires`, and the four sections. A new topic also
needs its `# <Topic name>` line in `index.md` and a `## Topics` link.

### After adding or editing rules

Always run:

```bash
tools/rules.py render   # topic index.md files, root index.md, SKILL.md finding-rules blocks
tools/rules.py lint     # verify the library before committing
```

`render` rewrites everything below the generated marker in each topic
`index.md`; edit the H1 and intro above it by hand, never the list.
`bin/check.sh` fails on a stale render.

## Cross-skill references

Link a rule by its file path (`<ID>--<slug>.md`), relative to the file
the link is in:

- **From a rule file or topic index** — three parent hops up to
  `skills/`, then `uv-best-practices/references/tools/UVP-040--tool-install-vs-groups.md`;
  one hop then `<topic>/<ID>--<slug>.md` for another topic in the same
  skill; the bare filename for the same topic.
- **From `SKILL.md`** — one hop up to `skills/`:

```markdown
See [`UV-007`](../containers-best-practices/references/uv-python/UV-007--uv-python-downloads.md)
in `containers-best-practices` for the container-side equivalent.
```

- **Same-skill topics from `SKILL.md`** — `references/<topic>/index.md`.

`tools/rules.py lint` checks that every linked path exists.

## What lint enforces

### Library lint (`tools/rules.py lint`)

Exits non-zero on:

1. **Rule filename** — a file in a topic directory, other than `index.md`, that is not `<ID>--<slug>.md`.
2. **Rule ID collision** — one ID in two files anywhere in the library (a prefix shared by two skills is a warning).
3. **Frontmatter** — invalid YAML, a duplicate key, a grepped key not on one line, an unknown `x-bp-` key, an `x-bp-optional` other than `true`, `type` other than `Best-Practice Rule`, a missing `title`/`description`, or a `TODO` placeholder.
4. **Tags** — an active rule without 1–3 lowercase kebab-case tags (a tag only one rule uses is a warning).
5. **`x-bp-requires` syntax** — a value that doesn't match the grammar above.
6. **`x-bp-when`** — a tag that is not a row of the skill's `## Applicability` table.
7. **Four-part body** — an active rule missing any of `**What.**`, `**Why.**`, `**How.**`, `**When NOT to apply.**`, or repeating a `## ID` heading.
8. **Retired rules** — `status` other than `deprecated`, or a `superseded_by` that does not exist.
9. **`SKILL.md`** — invalid frontmatter, `name:` not matching the directory, missing `description:`, a missing finding-rules block, or an unlinked topic (person and length of the description are warnings).
10. **Dead link** — a relative link in the root `index.md`, a `SKILL.md`, a topic index or a rule file to a non-existent path.
11. **Citation** — an active rule with a `Source:` that no URL follows, whose quote `rules.py quotes` would skip.

Warnings, which never fail the gate: a dated statement about the future whose
ISO date has passed ("scheduled to shut down on 2026-12-08"), and two rule
sets whose descriptions share at least 80% of their words.

### Marketplace portable-skill lint (`bin/lint-skills.py`)

Run by `bin/check.sh` alongside `tools/rules.py render --check` and
`tools/rules.py lint`. Hard failures on every `SKILL.md`:

- `name:` must be kebab-case and match the skill directory.
- `description:` must be present and `<= 1024` chars.
- Portable frontmatter contract: no Claude-only keys (`allowed-tools`,
  `model`, `hooks`, `context`, etc.) unless the skill is for Claude alone
  or they are unlocked by portable `context: fork`.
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

If unsure about scope (which prefix? which topic?) ask the user
before writing — the wrong prefix is harder to fix after the rule
ships than asking up front.
