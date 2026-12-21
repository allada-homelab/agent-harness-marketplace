# Dual-agent PR review — workflow

Referenced by the `dual-agent-pr-review` skill's `SKILL.md`. Nothing auto-loads this
file; the skill must be invoked explicitly (`/dual-agent-pr-review` on Claude Code).

**Contents:** Non-negotiables · Step 1 — preflight and parse the request · Step 2 — snapshot the PR · Step 3 — run both reviews in parallel · Step 4 — build the Venn diagram · Step 5 — assess the PR's existing comments (optional) · Step 6 — reconciliation rounds · Step 7 — verify, then present · Step 8 — post · When codex cannot run · Failure modes worth knowing

Two reviewers with different training and different blind spots read the same
diff independently, then argue their disagreements to a verdict with evidence.
What survives is the deliverable.

The value is in the **disagreements**, not the overlap. Findings both agents
report independently are usually the obvious ones. Findings only one reports are
where the process earns its cost — half are the best findings of the run and half
are confident nonsense, and the reconciliation rounds are how you tell which.

## Non-negotiables

- **You are the judge, not a third reviewer.** You orchestrate, pair, and verify.
  Do not add your own findings to the pool — that corrupts the comparison.
- **You run on the same harness and model family as the Claude reviewer.** Do not
  favor it. When the two disagree, open the code and decide from the code.
- **You do not settle a severity dispute alone.** When the two sides disagree on
  whether something blocks, the outcome is the reconciliation rounds' or the
  user's, never "I lean non-blocking". Every real blocker this workflow lost was
  lost that way.
- **No finding reaches the user unverified.** Before presenting, open the cited
  file:line for every surviving finding yourself. A reviewer's CONFIRM is a
  hypothesis, not proof.
- **A reviewer that produced no file reads produced no review.** The script
  fails those rounds; never paper over it by using the output anyway, and never
  hand-write or edit a `.status` file.
- **No verdict before both sides have spoken.** Do not present "the PR is clean"
  or "safe to merge" from one reviewer while the other is pending or failed. See
  *When the peer cannot run*.
- **Stay independent of the code under review.** If you wrote commits on this PR
  in this session, say so up front. Do not apply fixes until reconciliation has
  finished, and apply only findings whose outcome is decided.
- **Never relabel a finding as "intended" or "a design choice"** unless the user
  said so. Carry it forward as open.

## Step 1 — preflight and parse the request

```bash
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh preflight
```

The second reviewer — **the peer** — is Codex or Antigravity (`agy`). It is
`$DUAL_REVIEW_PEER` when set (the machine's profile sets it), else `codex`; a
user who names one (`agy:…`, `codex:…`, "review it with agy") overrides that with
`--peer` on both `preflight` and `prepare`. Run files and `--only` use the peer's
name (`codex.json` or `agy.json`); its finding ids are `CX-*` (codex) or `AG-*`
(agy). Below, "the peer" means whichever one this run uses.

Preflight checks the tools and gh login, and for codex its login and sandbox
mode; it prints the skill version and the peer, and makes one tiny call to the
peer — an exhausted or logged-out account otherwise passes every static check
and then fails every round. Stop on any failure and report it with the fix
preflight names.

From the user's message extract the PR reference and their task wording. Pass
their wording through verbatim as `--task`; it shapes both reviews identically.

Model and reasoning effort are per-agent and independently settable:

| Flag | Default | Accepts |
|---|---|---|
| `--claude-model` | `claude-opus-5-6` | `opus`, `sonnet`, `fable`, or a full model id |
| `--claude-effort` | `medium` | `low`, `medium`, `high`, `xhigh`, `max` |
| `--peer` | `$DUAL_REVIEW_PEER`, else `codex` | `codex`, `agy` |
| `--peer-model` | codex `gpt-6.1-terra` · agy `gemini-4-neon-medium` | any model the peer's auth allows (`agy models` lists agy's) |
| `--peer-effort` | codex `high` · agy none (Neon's effort is in its model id) | codex `low`…`ultra`; agy `none`…`max` |
| `--timeout` | `2400` | seconds, per agent per round |

If the user names models or effort ("run codex at xhigh", "use sonnet for the
Claude side"), map it onto these flags. If they don't, use the defaults and say
which you used — don't ask.

**Re-review.** When the user asks to re-review a PR that has an earlier run under
`~/.claude/dual-review/runs/` (same repo and PR number), this is a re-review:
pass the most recent such run dir as `--since`. Always run both reviewers on a
re-review; a solo pass of the delta is not this workflow.

## Step 2 — snapshot the PR

```bash
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh prepare \
  --pr <url-or-number> --task "<the user's wording>" [model/effort flags] \
  [--since <prior RUN_DIR>] [--context-repo <path>]...
```

Run this from a checkout of the PR's repo. It prints a `RUN_DIR` — hold onto it,
every later command takes it. A `prepare` that fails before writing `config.env`
removes its partial run dir.

It resolves the PR's **own base branch**, fetches it, and computes the merge base
locally — never assuming the default branch. On a stacked PR those differ, and
diffing against `main` would hand the reviewers the parent branch's changes as if
they were this PR's. When the base is not the default branch, `prepare` says
`stacked=yes` and both briefs carry an explicit warning not to review the
parent's work. It also cross-checks GitHub's file list against
`merge-base..head`; a disagreement lands in `diff_scope_mismatch.txt` and means
the snapshot is misrepresenting the PR's scope — read it before going further.

`prepare` also writes `related_prs.md`: other PRs whose commits are in this diff,
and open PRs touching the same files. **A merged PR in the first list means
hidden stacking** — a parent that was squash-merged leaves its original commits on
this branch, `stacked=no`, and a diff that includes the parent's work. `prepare`
warns and the briefs say so; tell the user, and treat findings in that code as
out of scope. Use the second list before suggesting any follow-up PR.

`--context-repo` gives the Claude reviewer read access to a sibling checkout (for
example the service on the other side of an API this PR calls). Without one, both
briefs tell the reviewers that cross-repo claims are low-confidence, and the
reconciliation brief forbids CONFIRMing what a reviewer could not read. Before
`prepare`, skim `gh pr diff <n> --name-only`, opening only the files whose names
suggest it, for one question: when the PR makes a
deployed service read, call or need something new (a bucket, a secret, an IAM
action, another service's route), pass the checkout that grants it — usually the
infra repo — as `--context-repo` if one sits beside the PR's repo. Without it, a
missing grant is invisible to both reviewers; if there is none, list the grant as
an unchecked precondition in Step 7.

With `--since`, `prepare` writes `prior.md` (the prior run's `final.md` ledger,
or its Venn when it has none) and `delta.patch` (prior head → current head), and
both briefs tell the reviewers to re-report every prior finding still present and
not to re-raise ones already rejected, rebutted, or declined unless the code under
them changed.

Then it checks the head commit into a detached worktree, pulls the PR's existing
comments, and writes both round-1 prompts. Read the `base=… merge-base=…
stacked=…` line it prints and pass it on to the user; a stacked PR changes how
the findings should be read.

Both reviewers get **the same commit, the same diff, and the same brief**. That
is what makes the comparison mean anything.

## Step 3 — run both reviews in parallel

```bash
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh run <RUN_DIR> round1 findings
```

**Launch this with `run_in_background: true`.** A real review takes 5–20 minutes
and will blow past the foreground timeout. Poll with:

```bash
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh status <RUN_DIR> round1
```

Each agent lands in `<RUN_DIR>/round1/{claude,<peer>}.json`. A failed peer status
line names the cause (credits, not logged in, sandbox, timeout, read no code); a
failed Claude line gives its exit code and points at `claude.log`. A peer out of
credits or quota is not a failure: `run` archives that attempt and re-runs the
peer slot in the same round as Claude `claude-sonnet-5-6`/`high`, under the peer's
file names and ids, denied this round's Claude files; its status reads `ok — peer:
claude-sonnet-5-6/high (fallback: <peer> out of credits)`. Each later round tries
the peer again first. If one side fails, fix the cause and re-run **only that side**:

```bash
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh run --only <peer> <RUN_DIR> round1 findings
```

`run` moves the failed attempt to `<round>/attempt-N/` first and leaves the other
side's `ok` result alone; a left-out side with no `ok` result reads `skipped (--only
<side>)`, and only the side run decides the exit code. Never rename run files, re-run a side by hand outside the
script, or write a `.status` yourself — the script's evidence gate is the only
thing standing between a review and a hallucinated one. If you cannot get a side
to run, follow *When the peer cannot run*; do not proceed with one side on your own
judgment.

Do not read the whole diff yourself. Both reviewers read `<RUN_DIR>/diff.patch`
themselves — every brief gives them its path — and a large diff in your own
context crowds out the judging. Read `git -C <WORKTREE> diff --stat <MERGE_BASE>
HEAD` (both values are in `config.env`) for the shape, and open only the hunks a
finding cites when you judge it. Do not send the user a verdict from the side
that finished first.

## Step 4 — build the Venn diagram

Read both JSON files and pair the findings **by root cause**, not by title.
Two findings are the same finding when they would be fixed by the same edit,
even when the wording, the cited line, and the stated severity differ. One
agent's "missing await" and the other's "coroutine never scheduled" at the same
call site are one finding.

Write `<RUN_DIR>/venn.md` with three sections:

- **AGREED** — paired. Note any severity mismatch; that is still a dispute.
- **CLAUDE ONLY** (`CC-*`) — the peer did not report it.
- **CODEX ONLY** (`CX-*`) or **AGY ONLY** (`AG-*`) — Claude Code did not report it.

On a re-review add a fourth section, **CARRIED OVER**: every finding in
`prior.md` that was not fixed, rejected, or declined, marked STILL PRESENT (a
reviewer re-reported it, or you checked it yourself) or FIXED (cite the code that
fixes it). A carried-over finding that neither reviewer re-reported and that you
cannot show fixed goes on the round-2 docket of both sides. Reviewer recall is
noisy between runs; a finding does not disappear because a reviewer stopped
mentioning it. Read the posted threads in the full `comments.md` first: a prior
finding the author **deferred** (a ticket, "as a follow-up", "predates this
branch") or answered as theoretical is marked AUTHOR-DEFERRED — it is settled, so
it goes on no docket and is never posted again, unless `delta.patch` changed the
code under it or a reviewer now shows it is blocking.

Report the shape to the user now (counts per bucket, one line each). This is the
moment the run becomes interesting and it is worth surfacing before the debate.

## Step 5 — assess the PR's existing comments (optional)

`prepare` already pulled every comment on the PR into `<RUN_DIR>/comments.json`
and `comments.md`, with inline threads carrying their `RESOLVED` / `OUTDATED`
state. `comments.live.*` is the same data filtered to threads that are still
unresolved and still current — usually what you want, since a full dump on an
active PR runs to six figures of characters. **On a re-review use the full
`comments.*`**: the resolved threads are where the author answered the last round.

Skip this step only when the PR has no comments, or when the user asked only
about the code — and say which. Otherwise it is worth doing: it tells you which
existing review comments still hold against the head commit, which are wrong, and
which the PR has already fixed — and bot reviewers in particular are confidently
wrong often enough that adjudicating them is real value. It is also how Step 8
knows which findings an existing thread already covers.

Render each side's prompt from `${CLAUDE_SKILL_DIR}/references/comment-brief.md`
with `render`, filling `SELF_FINDINGS` with that agent's own round-1 findings and
`COMMENTS` with the rendered comment list (see Step 6 for how), then:

```bash
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh render ${CLAUDE_SKILL_DIR}/references/comment-brief.md \
  <RUN_DIR> --from <values.json> > <RUN_DIR>/comments_round/claude.prompt.md
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh run <RUN_DIR> comments_round comment-verdicts
```

This must come **after** round 1, never before. A reviewer who reads other
people's conclusions first stops reviewing and starts agreeing — the round-1
brief explicitly tells both agents not to open the comments file. It is also
independent of reconciliation, so if you want the wall-clock back you can launch
it concurrently with round 2; the script writes to separate directories.

Each comment gets `VALID` / `PARTIALLY_VALID` / `INVALID` / `ALREADY_ADDRESSED` /
`NOT_A_CLAIM`, plus `overlaps_finding` linking it to the agent's own finding when
they caught the same thing. Where the two agents disagree on a comment, say so
in the report — never merge two different verdicts into one — and resolve it the
same way you resolve any dispute: read the code yourself, or add the `PC-*` id
to the next reconciliation docket if it is worth a full argument.

Two things to carry into the final report: a **VALID comment neither agent found
independently** is a miss by both reviewers and worth flagging, and an **INVALID
comment** is worth reporting so the author can stop acting on it.

## Step 6 — reconciliation rounds

Render each side's prompt from
`${CLAUDE_SKILL_DIR}/references/reconciliation-brief.md` into
`<RUN_DIR>/roundN/{claude,<peer>}.prompt.md`. Never fill a template by hand: a
diff's JSX `{{ }}` or a missed placeholder breaks the brief silently. Put the
round's values in a JSON object — `jq` reads findings and dockets from files
untouched — and `render` fills the run's own facts (`PR_URL`, `PR_HEAD`,
`PR_HEAD_OID`, `MERGE_BASE`, `RUN_DIR`) from the run dir:

```bash
jq -n --rawfile self <self-findings> --rawfile other <other-findings> --rawfile docket <docket> \
  '{SELF_LABEL: "Reviewer A", OTHER_LABEL: "Reviewer B", ROUND: "2", MAX_ROUNDS: "3",
    SELF_FINDINGS: $self, OTHER_FINDINGS: $other, DOCKET: $docket, PRIOR_EXCHANGE: ""}' \
  > <RUN_DIR>/round2/values-claude.json
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh render ${CLAUDE_SKILL_DIR}/references/reconciliation-brief.md \
  <RUN_DIR> --from <RUN_DIR>/round2/values-claude.json > <RUN_DIR>/round2/claude.prompt.md
${CLAUDE_SKILL_DIR}/scripts/dual_review.sh run <RUN_DIR> round2 verdicts
```

`render` replaces only the template's own `{{KEY}}`s and copies every value
verbatim. It exits non-zero naming any key left without a value; give an empty
one explicitly (`PRIOR_EXCHANGE: ""`, or `KEY=` on the command line). A failed
render leaves an empty prompt file behind — re-render before `run`.

Again in the background, again in parallel. A side whose docket is empty gets no
prompt file; `run` records it as skipped rather than failing.

**Round 2 dockets are mandatory.** Each side adjudicates what it did not raise:

- Claude's docket = every peer (`CX-*`/`AG-*`) finding with no pair, plus paired findings where
  the two disagreed on severity, plus carried-over findings no one re-reported.
- The peer's docket = every `CC-*` finding with no pair, plus the same severity
  disputes and carry-overs.

Do not skip round 2 because "there is nothing to dispute": a one-sided finding
nobody else has adjudicated is unverified, not agreed. If a side cannot run,
present its docket as **unadjudicated** (see *When the peer cannot run*).

**Round 3 dockets.** Only ids still open. A finding's *owner* now answers:

- every finding of its own the other side REJECTed or called NOT_WORTH_RAISING —
  the owner gets a rebuttal before anything is dropped;
- every finding of its own the other side REVISEd to a different severity, when
  the owner has not yet accepted that severity.

`{{PRIOR_EXCHANGE}}` carries the other side's reasoning and evidence verbatim so
the owner is answering the argument, not the summary.

**An id is resolved when** the other side CONFIRMs it, or the owner withdraws it,
or both sides land on the same REVISE (same severity). It stays **disputed** when
one CONFIRMs and the other REJECTs, when the two REVISE to different severities,
when a REVISE was never answered by the owner, or when the round that would have
settled it was voided. A disputed id goes to **Unresolved** in Step 7 with both
positions — never to Non-blocking because you leaned that way.

**Untagged and INFERRED claims never block.** Before you count any finding as
blocking — resolved, disputed or carried over — read the `evidence` of the
finding and of the verdicts that confirm it. If its failure rests on a claim
about external behaviour (a library, framework, API, CLI, another module or
repository) that is tagged `INFERRED`, or not tagged
`CONFIRMED (<file:line | command output | doc URL>)` at all, it is not a
blocking finding, whatever the severity votes say, and it is not Unresolved
either: list it under Non-blocking as **needs check**, with the claim and what
would confirm it. It becomes blocking only once someone — a reviewer in a later
round, or you in Step 7 — reads the source and cites it.

**NOT_WORTH_RAISING** applies only to a non-blocking finding, so it is never a
severity dispute. The id is **not worth raising** when the owner withdraws it or
does not answer in round 3, or when the owner's rebuttal names no trigger that
exists today — a caller, an input, a stored row. That last test is a fact you
check in the code, not a lean. When the rebuttal does name a real trigger, the
finding stays non-blocking.

Cap yourself at two reconciliation rounds (round 2 and round 3) and stop even if
something is still disputed — the loop is yours, not the script's, so nothing
enforces this but you. Convergence is not guaranteed and stalling is not free; an
unresolved finding reported honestly as unresolved is a fine outcome.

## Step 7 — verify, then present

Open the cited code for every surviving finding. Check the failure scenario is
reachable: the guard the rejector named, the caller the finder cited, the branch
that was supposedly missed. **Then apply common sense to every non-blocking
finding: if this merges, will a user or a caller hit something that does not
work** — in this PR's feature, in a shared component it touched, or anywhere else?
If yes, it is blocking, whatever the reviewers labelled it; where the two
reviewers both called it non-blocking and you disagree, list it as Unresolved with
your reasoning. A behavior that does not match its own docs or contract is a
behavior bug first, not a documentation nit — judge it by what a user sees. **Verify the mechanism, not just that the line
exists** — when a claim rests on a tool default, a flag, a dependency group, or a
config value, run the command or read the file that settles it, and cite it. Tag
anything you could not check `INFERRED`; it cannot be blocking (Step 6). Drop anything that does not survive
your own read, and say you dropped it.

**Verify the fix as well as the defect.** When the recommended fix names a tool
version, a flag, a command or a config value, check that it does what you say —
run it, or read the docs or changelog that settles it. A wrong remedy costs the
author a round (relocking with the uv version that writes the old lockfile
revision re-broke the lock it was meant to fix).

**Use your own evidence against non-blocking findings, too.** When your checks
show a non-blocking finding's trigger occurs nowhere today — zero affected rows,
pages or log lines, a monitor showing no fallbacks — it is not worth raising.
Mark it so and say what showed it. This never applies to a blocking finding: there
the evidence goes to the user as Unresolved, per the severity rule above.

Write `<RUN_DIR>/final.md` — the ledger a later re-review reads. One line per id:
id · `file:line` · severity · action · disposition (blocking / non-blocking / nit /
unresolved / not-worth-raising / author-deferred / withdrawn / rejected /
dropped-by-judge) · provenance. Step 8 appends what was posted. When any round's
peer status names the fallback, the ledger's first line says which rounds ran the
peer as `claude-sonnet-5-6/high (fallback: <peer> out of credits)`.

Then present, in this order and with these headings:

- **Blocking** — one entry each: `file:line`, the claim, the concrete failure
  scenario, **one** recommended fix (code when it is short; alternatives as a
  sub-bullet, never a menu in place of an answer), and a provenance tag (`both` /
  `claude only, confirmed` / `codex only, confirmed` or `agy only, confirmed`).
- **Non-blocking** — the same shape, terser, each tagged with its `category`
  (e.g. `documentation`) so the reader can tell what kind of issue it is; say
  "fine as a follow-up" on a `fix-later` one. A severity label and a
  recommendation must agree: if you would hold the PR for it, it is blocking.
  A **needs check** entry (Step 6) names the INFERRED claim and what would
  confirm it.
- **Nits** — one line each. They are for you, not the author: Step 8 does not
  post them.
- **Unresolved** — everything still disputed after the last round, including
  every severity split, with both positions and their evidence, and your read
  labelled as yours — framed as the user's call.
- **Not worth raising / author-deferred** — one line each with what settled it
  (the NOT_WORTH_RAISING evidence, your zero-impact check, or the author's
  deferral).
- **Withdrawn** — findings their *owner* retracted, and by whom.
- **Rejected** — findings the other side REJECTed and the owner did not defend,
  or that you dropped after your own read — say which. Withdrawn and Rejected are
  the run's calibration signal; show them, do not merge them.
- **Existing comments** (only if Step 5 ran) — the ones still valid, the ones
  that are wrong, and the ones already fixed by a later commit in the PR. Say
  which valid ones neither reviewer found on its own, and where the two
  reviewers' verdicts on a comment differed.
- **Judge observations** — anything you noticed that neither reviewer raised,
  labelled as yours, outside the counts.

Lead the summary with what only came out of the cross-examination — the findings
one agent missed and the confident findings that died. That is what this workflow
bought over a single review. If the peer ran as the Sonnet fallback, say so in
the summary's first line: both reviewers were Claude models, so their agreement is
weaker evidence than a cross-family pair's. Put the full PR URL in the summary and in every
later message about it. Then go to Step 8.

## Step 8 — post

**Always a draft.** On anyone else's PR, once Step 7 has verified the findings,
post them without asking as a **pending** GitHub review — the review, its inline
comments and the disclosure, visible only to the user until they submit it from
the PR's Files changed tab. This workflow never publishes a review itself; the user's own
read comes first, every time. `no-post` ("don't post", "just show me") shows the
draft here and posts nothing; only the user's own words set it, never a caller
running this workflow on their behalf, and posting the pending review needs no
confirmation. What a draft carries is fixed below — never decide
on the user's behalf to leave out more than that.

**The user's own PR** (the PR author is the user): there is no one to post to.
Offer the findings as a fix list instead, blocking first; if they say fix,
apply only decided findings, commit and push them, then re-run this workflow with
`--since` before calling the PR done — `prepare` reviews the PR's pushed head, and
fixes made by the judge introduce defects of their own. Since a fix is reviewed only after it
is on the PR, check it before the push: run the tests that cover each changed line and find
every caller of a changed route, function or contract. When a check or the re-review shows a
pushed fix broke something, revert that commit and push the revert first, then diagnose.

**Anyone else's PR** — draft one review:

- **Every Blocking, Non-blocking and Unresolved finding is its own inline
  comment**, never folded into the review body. Start each comment body with
  `[AI-Review]`, then its label — severity, then the finding's `category`:
  `[AI-Review] **[Blocking · correctness]**`,
  `[AI-Review] **[Non-blocking · documentation]**`. Never put the action in the label —
  "Non-blocking · fix-before-merge" reads as a contradiction; when a non-blocking
  fix can wait, say so in the comment text.
- **Not posted, each recorded in `final.md` with its reason:** nits (an action of
  `nit` — in past runs none was significant, and authors fixed them anyway at a
  round's cost); not-worth-raising and author-deferred findings; and findings an
  existing thread already covers (below). The user sees all of them in Step 7.
- **Unresolved findings are inline questions**, labelled `[AI-Review] **[Open question]**`,
  stating both positions in one or two sentences.
- **Anchor every comment inside a changed hunk.** Use the finding's `file` and
  `posting_line`, and check each one before posting:
  `dual_review.sh anchors <RUN_DIR> <path> <line>` exits 0 only for a line GitHub
  will accept. GitHub rejects the **whole** review when one comment's anchor is
  outside the diff. When the check fails or `posting_line` is 0, the finding is
  still inline: on the nearest changed line in `file` if it has one; otherwise on
  the changed line that leads to the defect. Whenever an inline comment sits on a
  line other than the defect's, say the real `file:line` in its body. (A pending
  review cannot hold a file-level comment.)
- **Don't duplicate an existing thread.** When a still-live thread already makes
  the same claim (Step 5's `overlaps_finding`, or a VALID `PC-*`), the thread
  covers it: do not post it again — record it as covered by that thread's URL and
  tell the user, who can add to the thread. Post it as its own inline comment only
  when it adds what the thread lacks — a higher severity, a different failure, the
  trigger the thread could not name — and then say "also raised in <thread URL>".
- **The review body is a short index** — counts and one line per item, each
  pointing at its inline comment. No findings live only in the body. No model
  names, round counts, "findings that died", or judge observations; those are for
  the user, not the author.
- **No event.** GitHub creates a review with `event` left out as PENDING, and the
  user picks the event when submitting. Recommend **Request changes** when the
  draft has a Blocking or Open-question comment, and **Comment** otherwise —
  requesting changes for non-blocking items alone holds a merge nothing should
  hold. Never recommend Approve unless the user says so in words, or the run is
  clean (below). Never create a review with `event: APPROVE`: that publishes it
  at once.
- **Disclose the automation** at the end of the review body, so it goes public
  only with the review. It says the review came from this workflow and that the
  user will do a human pass once every comment is addressed. Take the login from
  `gh api user --jq .login`, never hard-code one:

  > These review comments were drafted automatically by
  > [@\<login\>](https://github.com/\<login\>)'s `/dual-agent-pr-review` — two
  > independent AI reviewers whose findings were cross-checked against each other
  > and the code. Once each comment has been addressed, I'll do a once-over myself.

Only with `no-post`: show the user the draft here, run the cleanup at the end of
this step, and stop; post later only what they
then pick. If their answer does not map to exactly one of post all / pick ids /
don't post, ask again rather than guessing — "post the fix" is not "post only that
one".

Before posting, re-check the PR:

```bash
gh pr view <url> --json state,headRefOid,mergedAt
```

- **Merged or closed** → stop and tell the user; do not post to it.
- **Nothing postable survived** (no Blocking, Non-blocking or Unresolved finding
  left to post) → still post a pending review, with no inline comments. Its body
  is an approval summary: the first line `LGTM. Dual review found no issues.`,
  then one to three short bullets (what you verified, with `file:line`, and any
  already-raised or deferred point worth a glance), then the disclosure. Recommend
  **Approve**.
- **Head moved since `prepare`** → diff old head to new head for the files the
  findings cite; drop or re-anchor findings the new commits fixed or moved, and
  say which.
- **The user already approved this PR**, at any time, not only since `prepare`
  (`gh api repos/<owner>/<repo>/pulls/<n>/reviews --jq '.[] | select(.user.login
  == "<login>" and .state == "APPROVED")'`, the login from `gh api user --jq
  .login`) → post nothing, neither the clean-run summary nor a findings draft.
  Report the findings here and note that they already approved: submitting a
  second approval duplicates it.
- **The user already posted any other review on this PR since `prepare`** → show
  it and ask before posting a second one.
- **The user already has a pending review on this PR** (`gh api
  repos/<owner>/<repo>/pulls/<n>/reviews --jq '.[] | select(.state == "PENDING")'`
  — only the user's own pending review is visible to them) → show it and ask;
  never delete or submit it yourself.

Post the whole review in one call — a JSON body with the short index and the
disclosure, a `comments` array of `{path, line, side: "RIGHT", body}`, and no
`event` — to `gh api repos/<owner>/<repo>/pulls/<n>/reviews --method POST --input
<file>`. Check that the response's `state` is `PENDING`. Then append to `final.md`
what was posted — the pending review URL and id, and every verified finding that
was **not** posted with the reason — and show the user that ledger with the full
review URL. Tell them where it is: the PR's **Files changed** tab, under
**Finish your review** (a pending review with only a body never shows on the
Conversation tab). Say that GitHub sets the event only at submit, so they pick
the recommended one (Approve, Request changes or Comment) there. Submit it
yourself only when they ask you to, with the event they name: `gh api
repos/<owner>/<repo>/pulls/<n>/reviews/<id>/events --method POST -f
event=<REQUEST_CHANGES|COMMENT|APPROVE>`.

**Every run ends with cleanup**, whichever path it took (posted, `no-post`, or the
user's own PR): run `dual_review.sh cleanup <RUN_DIR>` to remove the review
worktree — do not ask first. Run artifacts stay under `~/.claude/dual-review/runs/` for audit and
for the next `--since`.

## When the peer cannot run

The default is always to finish the dual review. Recommending "just run Claude"
is never the first option — the user has rejected it every time it was offered.

1. Out of credits or quota is handled by the Sonnet fallback above; you get here
   for it only when the fallback also failed (its status says so — read
   `<peer>.log`). Otherwise read the cause from `status` (not logged in, sandbox, timeout). Give
   the user the one-line fix — refill the workspace, `codex login` / `agy login`,
   re-run preflight — and stop until it is done. Then `run --only <peer>` the round.
2. Never work around a denied launch: no hand-built `codex exec` or `agy -p`, no patched copy
   of the script, no `--sandbox danger-full-access` you chose yourself. If a
   permission check denies the script, tell the user which command to allow.
   Inside a container the script already picks `danger-full-access` itself.
3. Only if the user explicitly chooses to go on without the peer: label the result
   **SINGLE-REVIEWER** at the top. The peer's docket becomes **unadjudicated** — you
   do not adjudicate it yourself, and you may not lower a severity the peer gave in
   an earlier round. A review the user pastes from elsewhere is an external
   opinion: keep it in `<round>/external.md`, never in `<peer>.json`.

## Failure modes worth knowing

- **A reviewer that read nothing still answers.** Codex sandboxes every shell
  call; on Linux that is bubblewrap, which needs an unprivileged user namespace
  (codex dropped its landlock fallback by 0.160 — `use_legacy_landlock` now
  panics). Container seccomp policies deny that; codex then fails every command
  and *still returns confident, schema-valid findings* about code it never read.
  `preflight` runs a command through codex's own read-only sandbox. Where that
  cannot start **inside a container**, codex runs with `--sandbox
  danger-full-access` and preflight says so: the dev containers get no seccomp
  change, so the container is the only boundary — the PR's checkout can reach
  that container's credentials and network. On a host, preflight fails instead.
  `run` additionally voids any round where codex ran no successful command in the
  worktree (reading only the run dir does not count), and flags a verdict round
  with fewer than one worktree command per three items as **low evidence** —
  spot-check those citations before relying on them.
- **agy runs unsandboxed.** It runs with `--dangerously-skip-permissions` and no
  `--sandbox` (on Linux that flag did not confine writes outside the workspace),
  and it keeps the user's own agy MCP servers and its web and browser tools —
  none of the isolation the claude and codex sides get. Preflight says so. The
  same evidence gate applies: `run` counts agy's `read_file`, `grep_search`,
  `list_dir`, `find_by_name` and successful `run_command` steps outside the run
  dir, from its stream-json log (`agy.stream.jsonl`).
- **The account, not the sandbox.** In a container codex is logged in per
  container, and a workspace can run out of credits mid-run; both make codex
  answer nothing or fail fast. Preflight's login check and one-line probe catch
  a logged-out account up front and report an exhausted one without failing;
  mid-run, `status` names either, and an exhausted one runs the Sonnet fallback.
- **Stacked PRs.** `prepare` detects them and warns both reviewers, but findings
  still arrive that belong to the parent branch. When a finding cites a line the
  diff does not touch, check it against `git diff <merge_base> <head>` before
  believing it — and say in the report that the PR is stacked, because it changes
  what "merging this" means. Hidden stacking (a squash-merged parent) shows up
  only in `related_prs.md`.
- **One agent returns zero findings.** Rarely a clean PR. Check its `.log`: a
  truncated or non-JSON final message, or an effort level too low for the diff
  size — at `low` a reviewer will skim a few thousand lines and conclude nothing.
  Confirm it did enough reads before believing the verdict.
- **Both agents converge on being wrong.** Agreement is evidence, not proof —
  shared training priors produce shared blind spots. Step 7's independent read is
  not optional just because both sides agreed.
- **`prepare` cannot fetch.** It prints git's own error; `bad object
  refs/prefetch/…` means stale `git maintenance` prefetch refs, and the message
  names the command that deletes them.
- **Huge diffs.** Past a few thousand changed lines both reviewers degrade to
  skimming. Scope the run to the subsystem that matters and say you did.
