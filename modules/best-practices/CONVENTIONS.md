# Best-practices library — conventions

This is the canonical format spec for every skill in the
`best-practices` module. Human-readable companion to
[`skills/meta-best-practices/SKILL.md`](skills/meta-best-practices/SKILL.md),
which is the same content shaped for in-session use by the agent.

If you're about to add a new rule, a new topic, or a new domain skill,
read this first.

---

## Library shape

The module root is an [OKF v0.3](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md)
bundle. Every rule is one concept file.

```
index.md                              # bundle root: okf_version + title + description, then a generated topic list
skills/<domain>-best-practices/
├── SKILL.md                          # entry point: description, Finding rules, Coverage, Applicability, Topics
├── references/
│   ├── <topic>/
│   │   ├── index.md                  # H1 + optional intro by hand, rule list generated below it
│   │   ├── <ID>--<slug>.md           # one rule: YAML frontmatter, then What / Why / How / When NOT to apply
│   │   └── ...
│   └── <procedure>.md                # optional plain reference file that is not a rule (e.g. review.md)
└── examples/                         # optional: complete, verified standalone templates
    └── ...
```

- **One skill per domain.** A "domain" is roughly "the body of practice
  for one tool, language, or ecosystem" — `containers`, `uv`,
  `python`, `fastapi`, `go`, `grpc`, `databases`, `repo`. Cross-domain
  content lives in whichever domain it leans toward, with markdown
  cross-links the other way.
- **`SKILL.md` is lean.** It carries the YAML frontmatter, a
  `## Finding rules` section near the top, a short "when to apply" and
  `## Coverage` section, an optional `## Applicability` table, the
  generated `Last checked` paragraph, and a `## Topics` list that links each
  topic's `index.md`. It never lists individual rules.
- **A topic directory carries the rules.** One directory per topic; one
  file per rule. Its `index.md` lists every rule with its one-line
  summary, grouped by applicability tag. An agent reads the index, then
  only the rule files that apply.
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
- **Single-prefix, multi-topic layout is the standard.** Most domain
  skills use one prefix spread across several topic directories (for
  example `PY-*` across `project-layout/`, `typing/`, `linting/`,
  `testing/`, `async/`, `logging/`, `packaging/`, `security/`,
  `profiling/`; similarly `UVP-*`, `GO-*`, `GRPC-*`, `QPKG-*`, `REPO-*`, `SH-*`).
- Multi-prefix skills are also fine when a skill covers clearly
  separated sub-domains or tool families (`containers-best-practices`
  uses `DOCKER`, `DEVC`, `COMPOSE`, `BUILDX`, `SEC`, `UV`, `GOC`,
  `NODE`, `RUST`; `databases-best-practices` uses `SQLITE`, `PG`;
  `claude-code-best-practices` uses `CC`, `PROMPT`).
- A new skill picks one or more new prefixes; check the generated
  [`index.md`](index.md), which lists every topic's prefixes, and
  [`README.md`](README.md) (for retired / reserved prefixes) first. Don't
  reuse a prefix that already exists in another skill — `tools/rules.py
  lint` warns on cross-skill prefix collisions.

### Rules for the number

- Zero-padded to 3 digits (`001` not `1`). Allows up to 999 rules per
  prefix before you have to grow to 4 digits.
- Sequential within a prefix. Gaps are allowed (retired rules) but
  reuse is not — once `DOCKER-010` is published, never resurrect that
  number with a different rule.
- `tools/rules.py new` assigns the next number (one past the highest
  rule file for the prefix, retired and archived ones included); `tools/rules.py
  lint` rejects an ID used by two files anywhere in the library.

### Retiring or consolidating a rule

Never delete a rule file: links and citations to its ID must keep
working, and the file is what stops the number being reused. Rewrite it
as a deprecated stub — keep its filename, drop the body, and point at
the rule that replaces it:

```markdown
---
type: Best-Practice Rule
title: DOCKER-010 (retired)
description: Retired; consolidated into SEC-006.
status: deprecated
superseded_by: ../security-build/SEC-006--buildkit-secret-mounts.md
---

Retired; consolidated into [SEC-006](../security-build/SEC-006--buildkit-secret-mounts.md). The ID is never reused.
```

`superseded_by` is optional (a rule retired outright has none). The
topic index lists deprecated rules under "Retired (IDs never reused)".

### Archiving a rule

A rule that is correct but not worth anyone's attention (the tool's default
already does it, or it only pays off in a large organization) is archived, not
retired: `tools/rules.py archive <ID>...` moves its file, unchanged, to
`archive/<skill>/<topic>/`. That directory is outside every skill, so no index,
search recipe or audit shows the rule. Links to it become plain IDs, a
retired rule that named it as `superseded_by` loses that line, and its number
stays taken. `tools/rules.py unarchive <ID>...` moves it back. Run
`render` and `lint` after either.

To keep a rule for new code and only leave it out of audits, set
`x-bp-optional: true` instead.

## Severity scale

Every rule has an implicit severity used in audit / scan tooling and
in the discussion when the agent proposes fixes. The scale is:

| Severity | Meaning |
|---|---|
| **high** | Active security risk, real data-loss risk, or silently-broken behavior that ships to production. |
| **medium** | Bloat, cache misbehavior, observable performance regression, or a likely-but-not-certain failure mode. |
| **low** | Quality-of-life, readability, or hygienic — the project keeps working without fixing it, but it's a real improvement. |
| **needs-judgment** | Rule may or may not apply depending on context the agent can't determine from the file alone. Surface as a question, not a finding. |

Severity is **not** stored in the rule entry, and no table maps rules to
severities. The `best-practices-audit` skill assigns it per finding, for
the repository being audited, because the same rule can be high-severity
in production and low-severity in a throwaway dev container — context
decides. (A per-domain severity table was tried in the retired
`containers-audit` skill; it drifted, missing 35 newer rules by
2026-11-30.)

## Rule file shape

A rule lives at `references/<topic>/<ID>--<slug>.md`. The slug is 2–5
lowercase kebab-case words naming the rule's subject
(`PY-041--blocking-io-in-async.md`). It is chosen when the rule is
created and then frozen: the ID is the rule's identity, so a retitled
rule keeps its filename. Rename a file only when its slug has become
misleading; `tools/rules.py lint` then names every link still pointing
at the old path.

```markdown
---
type: Best-Practice Rule
title: Never call blocking I/O inside async; use debug mode
description: Never call blocking I/O inside async (`requests`, `time.sleep`, sync DB drivers); in dev, enable asyncio debug mode.
tags: [asyncio, performance]
x-bp-when: asyncio
x-bp-requires: python>=3.11
---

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

Frontmatter (the OKF keys plus this library's `x-bp-` profile keys):

| Key | Required | Meaning |
|---|---|---|
| `type` | yes | Always `Best-Practice Rule`. |
| `title` | yes | The rule's one-line title. |
| `description` | yes | The one-line summary an agent acts on from the topic index without opening the file. Name the concrete thing (flag, key, API) and the verdict. |
| `tags` | yes, 1–3 | Cross-cutting subjects that link rules across skills (`asyncio`, `secrets`, `supply-chain`). See "Tags". |
| `x-bp-when` | no | The rule's applicability tag. See "Applicability". |
| `x-bp-requires` | no | The rule's version floor. See "Version floors". |
| `x-bp-optional` | no | `true` makes the rule optional by default: `rules.py checklist` leaves it out of an audit unless run with `--include-optional`. The only accepted value is `true`; a required rule omits the key. |
| `status`, `superseded_by` | retired rules only | See "Retiring or consolidating a rule". |

Notes:

- **Every key sits on one line** (`tags: [a, b]`, never a block list) so
  `grep '^key: '` finds it. Quote a value that contains `: ` or starts
  with a backtick or other YAML indicator. No key appears twice.
- **The title lives only in frontmatter.** The body starts at
  `**What.**`; no `## ID — title` heading.
- **`What/Why/How/When NOT to apply` are bold-prefixed paragraphs**,
  not subheadings. `tools/rules.py lint` enforces that all four appear
  in every active rule.
- **No "TODO" or "WIP" markers in published rules.** `tools/rules.py
  new` writes a stub whose `TODO` placeholders lint rejects, so a
  half-written rule cannot land.
- **Provenance keys are written by `tools/rules.py stamp`**, never by
  hand. See "Provenance".

## Provenance (`generated`, `verified`, `sources`)

A rule may carry the OKF v0.3 provenance keys. They say what it was
checked against and whether that check still covers its current text:

```yaml
generated: {by: "process:rules-sweep", at: "2026-12-02T10:14:03.512094Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-02T10:14:03.512094Z", x-bp-against: "uv 0.13.7 (1a2b3c4d5e6f)"}
sources:
  - {id: "uv-sync", resource: "https://github.com/astral-sh/uv/blob/1a2b3c4d5e6f/docs/concepts/projects/sync.md"}
```

- `generated` is the last meaningful change to the rule's content.
- `verified` is a history of checks; a check counts only while its `at`
  is at or after `generated.at` (OKF §5.3). A `human:` actor makes the
  rule human-reviewed; any other actor, machine-confirmed. `x-bp-against`
  names the upstream versions the check read.
- `sources` lists the upstream pages the rule rests on, pinned to the
  commit that was read; cite one in the body with a `[^id]` footnote
  when a claim needs it.

Write them only with `tools/rules.py stamp`, which uses the real time
and keeps earlier checks:

```bash
# the apply step of a rules-sweep, for each rule it wrote or confirmed
tools/rules.py stamp <rule-file>... --by process:rules-sweep [--changed] \
  --verified-against "uv 0.13.7 (1a2b3c4d5e6f)" --source uv-sync=<pinned URL>

# after you change a stamped rule's content by hand
tools/rules.py stamp <rule-file> --by human:<you> --changed
```

`--changed` moves `generated`, so every earlier check stops counting
until the rule is verified again. Skip it only for an edit that changes
no meaning (formatting, a link fix). Rules without provenance are valid
and simply unverified.

## Tags

`tags` link rules across skills: `asyncio` finds the Python and FastAPI
async rules together, `secrets` the container, repo and Claude Code
ones. Lowercase kebab-case, 1–3 per rule. Never tag a rule with its own
skill domain or topic — the path already says that. Reuse an existing
tag before coining one; `tools/rules.py lint` warns about a tag only one
rule uses.

## Version floors (`x-bp-requires`)

A rule whose **How** only works from some version on carries an
`x-bp-requires` key. The topic index repeats it after the summary as
`_(requires …)_`.

```yaml
x-bp-requires: python>=3.15
```

Syntax: `<component>>=<version>` terms, each optionally followed by
` (preview)` or ` (preview: <feature>)` for a feature behind a preview
or experimental flag. `, ` joins terms that are all required; ` or `
joins alternatives — e.g. `uv>=0.13 (preview: check-command), python>=3.12`
or `python>=3.13 or typing-extensions>=4.10`. Components are
lowercase names (`python`, `go`, `sqlite`, `postgres`, `uv`, `ruff`, `ty`,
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

Prefer `git grep` / `git ls-files` over raw recursive `grep -r .` in
`Detect` commands so untracked artifacts (`.venv/`, `node_modules/`,
`target/`) are never scanned.

A rule that matters only for some repositories sets `x-bp-when: <tag>`.
A rule without it applies to every project in the domain. Each topic
index groups its rules under "Applies to every project" and one
"When: `<tag>`" heading per tag, so an audit runs the detect commands
once, then reads the first group plus the groups whose tag matched.
`tools/rules.py checklist` writes the same grouping as a fill-in audit
checklist: an overview row per skill and per tag (`applies` / `n/a`),
then one row per rule (`pass` / `fix` / `review` / `n/a`, each with
evidence); `rules.py checklist --verify` fails until every row that the
overview did not mark `n/a` is filled. With `--repo <dir>` it runs each
`Detect` command there and marks the tag row from its output, so a cell
that breaks the one-printing-command rule mis-marks every audit.
A passing `--verify` records each rule's status, with the audited repo
and commit that `--repo` wrote into the overview, in one JSON file per
checklist under `$XDG_STATE_HOME/best-practices/results/`, outside every
checkout; `rules.py results` counts each rule's statuses across those
audits, the rules most often `n/a` or skipped first.

Skills with separable repo shapes (`containers-best-practices`,
`python-best-practices`, `uv-best-practices`, and others) define an
`## Applicability` table. A skill without one has no tags, and
`tools/rules.py lint` rejects any `x-bp-when` in it.

## `SKILL.md` shape

Every domain skill's `SKILL.md` follows this skeleton:

```markdown
---
name: <domain>-best-practices
description: <third-person sentence with strong trigger keywords. Mention the file types, tools, and prompts that should activate this skill.>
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

- <Specific trigger 1 — file types, tool names, prompts>
- <Specific trigger 2>

## Coverage

Topics this skill covers, for matching against the task at hand:

- **<Topic 1>** (`<topic1>/`) — <key subtopics covered>
- **<Topic 2>** (`<topic2>/`) — <key subtopics covered>

## Applicability

<!-- Optional: include when rules split across repo shapes. -->

<!-- upstream: generated by tools/rules.py render from upstream.json -->
Rules were last checked on YYYY-MM-DD against <upstream versions>.
<!-- /upstream -->

## Topics

Each topic's `index.md` lists its rules with a one-line summary, grouped by applicability tag.

- [<Topic 1>](references/<topic1>/index.md)
- [<Topic 2>](references/<topic2>/index.md) — <optional routing note: what to read alongside it>
```

Key details:

- **`user-invocable: true`** on every skill, so a user can load any
  rule set by name from the slash-command menu; Claude still
  auto-activates it from the description. Add `argument-hint:` only
  when the skill takes arguments: dual-mode interactive skills (like
  `qpkg-best-practices`) and `best-practices-audit`.
- **`## Finding rules` belongs in the top 50 lines** (right after the
  intro paragraph). `tools/rules.py render` writes the block between
  its markers — the layout, the lookup and search commands with this
  skill's own example ID and tags, and the audit procedure. Never edit
  inside the markers; put skill-specific guidance after them.
- **`## Topics` links every topic directory exactly once**;
  `tools/rules.py lint` fails on a topic it does not link.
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
   hard failure) and at least 80 characters (`tools/rules.py lint`
   warning).
7. **Valid YAML.** Quote the value, or avoid `: ` inside it; an
   unquoted `: ` breaks every YAML parser that reads the file.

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
tools/rules.py new <skill> <topic> <PREFIX> <slug> "title of the rule"

tools/rules.py new python-best-practices async PY taskgroup-except-star "Catch TaskGroup failures with except*"
tools/rules.py new repo-best-practices github-actions REPO pin-actions-by-sha "Pin GitHub Actions by commit SHA"
```

`new` writes `references/<topic>/<PREFIX>-<next>--<slug>.md` with the
frontmatter and the four-part body as `TODO` placeholders, creating the
topic directory if needed. Fill in `description`, `tags`, any
`x-bp-when` / `x-bp-requires`, and the four sections, then run:

```bash
tools/rules.py render && tools/rules.py lint
```

A new topic also needs a `# <Topic name>` first line in its `index.md`
(render creates a placeholder) and a link from the skill's `## Topics`.

## Adding a new domain skill

```bash
# from the module root
tools/new-skill.sh <domain>
```

Creates `skills/<domain>-best-practices/{SKILL.md, references/}` from
`tools/templates/SKILL.md.tmpl`. Edit the `description:`, "When to
apply", `## Coverage`, optional `## Applicability`, and `## Topics`
sections, then add rules with `tools/rules.py new`.

## Cross-skill references

Link a rule by its file path. Depth depends on where the link lives:

- **From a rule file or topic index** (three parent hops up to `skills/`):

  ```markdown
  See [UVP-040](../../../uv-best-practices/references/tools/UVP-040--tool-install-vs-groups.md)
  in `uv-best-practices` for the project-level rule.
  ```

- **From a rule in another topic of the same skill**: `../<topic>/<ID>--<slug>.md`.

- **From `SKILL.md`** (one parent hop up to `skills/`):

  ```markdown
  See [`UV-007`](../containers-best-practices/references/uv-python/UV-007--uv-python-downloads.md)
  in `containers-best-practices` for the container-side equivalent.
  ```

- **Same-skill assets from `SKILL.md`**: `references/<topic>/index.md`,
  `./examples/README.md`.

`tools/rules.py lint` verifies that every relative link path resolves.

## What `tools/rules.py` checks and writes

Run it from anywhere (`uv run --script` installs PyYAML on first use);
`bin/check.sh` at the repo root runs `render --check` and `lint`.

### `tools/rules.py lint`

Exits non-zero on:

1. **Rule filename** — a file in a topic directory other than `index.md` that is not `<ID>--<slug>.md` (`^[A-Z]{2,7}-[0-9]{3,}`, then a lowercase kebab slug).
2. **Rule ID collision** — the same ID in two files anywhere in the library. (A prefix used by two skills is a warning.)
3. **Frontmatter** — missing or invalid YAML, a duplicate key, a grepped key (`type`, `title`, `description`, `tags`, `status`, `superseded_by`, `x-bp-when`, `x-bp-requires`, `x-bp-optional`) not written on one line, an unknown `x-bp-` key, an `x-bp-optional` other than `true`, `type` other than `Best-Practice Rule`, a missing `title` or `description`, or a `TODO` placeholder.
4. **Tags** — an active rule without 1–3 lowercase kebab-case tags. (A tag used by one rule only is a warning.)
5. **`x-bp-requires` syntax** — a value that doesn't match the grammar in "Version floors".
6. **`x-bp-when`** — a tag that is not a row of the skill's `## Applicability` table.
7. **Four-part rule body** — an active rule missing any of `**What.**`, `**Why.**`, `**How.**`, or `**When NOT to apply.**`, or one that repeats a `## ID` heading.
8. **Retired rules** — a `status` other than `deprecated`, or a `superseded_by` that does not exist.
9. **`SKILL.md`** — missing or invalid frontmatter, `name:` not matching the directory, a missing `description:`, a missing `finding-rules` block, or a topic directory not linked from it. (Description person and length are warnings.)
10. **Dead local link** — a relative link in `index.md`, a `SKILL.md`, a topic index or a rule file whose path does not exist (fragment anchors are not checked).
11. **Citation** — an active rule with a `Source:` that no URL follows, whose quote `rules.py quotes` would skip.

Warnings, which never fail the gate: a dated statement about the future whose
ISO date has passed ("scheduled to shut down on 2026-12-08"), and two rule
sets whose descriptions share at least 80% of their words.

### `tools/rules.py render`

Writes three generated outputs; `render --check` exits non-zero when any
is stale:

1. **Each topic `index.md`** — everything below
   `<!-- rules: generated by tools/rules.py render; … -->`: every rule's
   ID, file link, `description` and version floor, grouped under
   "Applies to every project", one "When: `<tag>`" heading per
   applicability tag, and "Retired". The H1 and intro above the marker
   are hand-written and kept.
2. **The root `index.md`** — the bundle frontmatter is kept; below it,
   one section per skill listing its topics, rule counts and prefixes.
3. **Each domain `SKILL.md`'s `finding-rules` block.**

### Marketplace portable-skill lint (`bin/lint-skills.py`)

Enforced as hard failures by `bin/check.sh`:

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
