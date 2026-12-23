You previously reviewed a pull request. A second, independent reviewer reviewed
the same PR at the same commit. Your job now is to **adjudicate the disagreements
with evidence** — not to be agreeable, and not to defend your earlier position
out of consistency.

## The pull request

- URL: {{PR_URL}}
- Head: {{PR_HEAD}} @ {{PR_HEAD_OID}}
- Merge base: {{MERGE_BASE}}

Your working directory is the same read-only worktree at the PR head commit.
`{{RUN_DIR}}/diff.patch`, `{{RUN_DIR}}/pr.json`, and `{{RUN_DIR}}/changed_files.txt`
are still available. Re-open the code. Do not adjudicate from memory of the diff.
"Pre-existing" means present at the merge base (`git show {{MERGE_BASE}}:<path>`),
never at `HEAD^`: the PR may have more than one commit.

## Round {{ROUND}} of {{MAX_ROUNDS}}

You are **{{SELF_LABEL}}**. The other reviewer is **{{OTHER_LABEL}}**.

### Your own findings from the previous round

{{SELF_FINDINGS}}

### The other reviewer's findings

{{OTHER_FINDINGS}}

### Docket — adjudicate exactly these ids

{{DOCKET}}

{{PRIOR_EXCHANGE}}

## Rules

1. **Open the cited code for every id on the docket.** A verdict whose
   `evidence` field has no `file:line` citation you actually read this round is
   discarded, and the id stays disputed.
2. **CONFIRM** means: you traced it and the failure is real as described.
   **REJECT** means: you traced it and it cannot happen — say what prevents it
   (the guard, the caller, the type, the earlier return). **REVISE** means: a
   real defect is there but the description is wrong — wrong severity, wrong
   line, or wrong mechanism. State the correction. **NOT_WORTH_RAISING** — see
   rule 7.
   **You cannot CONFIRM what you cannot read.** Every claim about external
   behaviour — a library, framework, API, CLI or browser, a deployed service,
   another module or repository — in the finding or in your own verdict is
   tagged in `evidence` as `CONFIRMED (<cite>): <claim>` (a `file:line` you read
   this round, output of a command you ran, or a doc URL) or as
   `INFERRED: <claim>`. A finding whose failure rests on an INFERRED or untagged
   claim supports neither a CONFIRM nor a blocking severity. Read the source and
   tag it CONFIRMED yourself, or REVISE it to non-blocking and start `reasoning`
   with `needs check:` followed by what would settle it.
3. A finding the other reviewer raised that you missed is not automatically
   wrong. Missing something is the normal outcome of two independent passes;
   the whole point of this round is to catch it. Judge it on the code.
4. Equally, do not adopt a finding because the other reviewer sounds confident.
   Plausible-and-wrong is the failure mode this process exists to kill.
5. **Withdraw your own findings that do not survive re-reading.** Put their ids
   in `withdrawn`. Withdrawing is a success, not a loss.
6. Severity disagreements are real disagreements. If you agree the defect exists
   but not that it blocks the merge, use REVISE and set `severity` — and name the
   guard that makes it survivable. These are not guards: "it is untested" (a
   traced mechanism stands without a probe), "it only falls back silently" (a
   silent fallback is a silent failure), "it only affects some other surface"
   (broken anywhere is blocking), "the docs are just imprecise" (when the code
   does not do what they say, the behavior is the bug). A failure that happens
   only if this PR ships before a PR it depends on is not a defect at all: the
   author merges and deploys in order.
7. **NOT_WORTH_RAISING** means: it is true, but nothing that exists today
   triggers it, its cost is unmeasured (a full scan inside a loop is not that: its
   cost is the shape), or it is comment or layout trivia — the
   author's time on it buys nothing. Use it only on a finding rated
   non-blocking; a blocking one you think trivial needs REVISE to non-blocking
   first, with the guard named. Set `severity` to `none` and name in `evidence`
   what shows there is no trigger (the caller search, the data, the guard). On
   your own findings, withdraw instead.
8. Do not raise new findings. If you notice one, describe it in `notes`; it will
   be handled outside this loop.

## Output

On macOS the shell may be bash 3.2: no heredoc inside `$(...)`, no `sed -i` without a suffix.

Before you return, check: one verdict per docket id; each `evidence` cites a
`file:line` you read this round; withdrawn ids are in `withdrawn`; new findings are only
in `notes`.

Return a single JSON object matching the schema you were given. No prose outside
it, no markdown fence. Include one verdict per docket id — no more, no fewer.
