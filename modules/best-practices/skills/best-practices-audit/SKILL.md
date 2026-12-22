---
name: best-practices-audit
description: Audit a repository against every best-practices rule skill (containers, uv, Python, FastAPI, databases, repo hygiene, shell, Go, gRPC, QPKG, Claude Code) with a fill-in checklist that gives each rule pass, fix, review or n/a plus evidence, split across agents by topic file, gated by `rules.py checklist --verify`; then offers each fix one at a time with per-finding approval. Use when asked to audit, scan or harden a repo, its Dockerfiles, compose files, dev containers, Python or CI setup against best practices; never autofixes.
user-invocable: true
argument-hint: "[path] [skill...]"
---

# Best-practices audit

Audit target: $ARGUMENTS. The first argument is the path to audit (default:
the current directory); any further arguments name the `*-best-practices`
skills to audit (default: all of them).

Boundaries for the whole run: read files and search the tree freely; edit a
repository file only after explicit per-finding approval in Step 6; never
delete or move files; never run builds, `docker`, deploys or anything that
changes state outside the checklist directory. If the target path is outside
the current repository, refuse and ask the user to change into it first.

Every command below runs from this skill's directory unless it says
otherwise; the rule skills are its siblings (`../<skill>/`).

## Step 1 — Write the checklist

Pick a checklist directory outside the audited repository (the harness's
scratch directory if it has one, else a fresh temporary directory), then:

```
uv run --script ../../tools/rules.py checklist <checklist-dir> [<skill>...] --repo <repository-root>
```

With no skill names it covers every rule skill, so the overview records an
explicit `n/a` for each skill the repository does not use. Rules marked
`x-bp-optional: true` are left out, and the overview says how many; add
`--include-optional` when the user asks for every rule. `--repo` prefills
the tag rows (Step 2). Tell the user the checklist directory's absolute path.

## Step 2 — Fill the overview

In `<checklist-dir>/00-overview.md`, for each skill:

1. The `every project` row: does the repository have the files this skill
   covers (the skill's `## When to apply this skill` section)? Mark it
   `applies` or `n/a`, with evidence such as `git ls-files '*.py'` and its
   count. An `n/a` here exempts the whole skill.
2. Each tag row: `--repo` has already run its Detect command from the
   repository root and marked it: output → `applies` with the first match as
   evidence, no output → `n/a` with `detect: no match`. A row still `todo` is
   one whose command failed (its evidence says how): run the command from the repository root yourself, or judge the
   tag from the files, and mark it. Change a prefilled row only with
   evidence that the command misread the repository. An `n/a` exempts that
   tag's `When:` section in every topic file.

## Step 3 — Fill the topic files

Each topic file (`<checklist-dir>/<skill>/<topic>.md`) has one row per rule.
For every row outside an exempted section:

1. Read the rule file, `../<skill>/references/<topic>/<ID>--*.md`. The
   one-line title drops the caveats; the **When NOT to apply** part decides
   many rows.
2. Check the repository and set Status and Evidence:
   - `pass` — the rule is met. Evidence: the `file:line` or command output
     that shows it.
   - `fix` — the repository breaks the rule. Evidence starts with a
     severity, then the `file:line` and the change needed, e.g.
     `[high] Dockerfile:18 runs as root in the final stage; add USER`.
     Severity follows the scale in `../meta-best-practices/SKILL.md`
     (high / medium / low) and is judged for this repository: the same
     rule can be high in a production image and low in a throwaway dev
     container.
   - `review` — whether the rule applies depends on context the files
     cannot show (an accepted risk, a deployment target, a team
     decision). Evidence: the question to ask the user.
   - `n/a` — the rule does not apply. Evidence: which part of the rule's
     **When NOT to apply** (or which missing file) rules it out.
3. Write a `|` inside a cell as `\|`.

**Splitting the work.** When the harness can run subagents, give each one or
more topic files of skills that apply, and write each agent's name in the
overview's Owner cell for its files. Brief each agent with: the repository
path, the checklist directory, its topic files, the instructions in this
step, and that it edits only its own topic files and never the repository.
Without subagents, fill the topic files yourself, one at a time.

## Step 4 — Verify

```
uv run --script ../../tools/rules.py checklist --verify <checklist-dir>
```

It exits 1 and names every row still `todo`, with an unknown status, or
without evidence. Fill those rows and run it again until it exits 0; the
passing run records each rule's status outside the repository (its last
line names the file). Before
you trust a subagent's rows, open the evidence of a few of its `pass` rows
and confirm it matches the repository.

## Step 5 — Report

Print one report: the counts line from `--verify`, then every `fix` row
ordered high → medium → low (rule ID, file:line, the change), then every
`review` row as a question for the user, then the checklist directory's
absolute path. If there are no `fix` rows, stop here.

## Step 6 — Interactive fix loop

Walk the `fix` rows from high to low. For each one, ask the user — with the
harness's structured question tool when it has one, otherwise a numbered
prompt (`Reply with 1=apply, 2=skip, 3=diff, 4=skip-file, 5=stop`) answered
on the next turn:

- **Apply this fix** — make the edit and say what changed.
- **Skip this finding** — leave it; move on.
- **Show me the diff first** — print the proposed old and new text, then ask again.
- **Skip rest of this file** — move to the next file's findings.
- **Stop auditing** — end the loop and go to the summary.

**Never apply a fix without explicit per-finding approval.** For each
approved fix, re-read the file first (it may have changed since the scan),
make the smallest edit that meets the rule, and for a non-trivial change
(say, a restructure into a multi-stage build) describe it in words and get a
second yes before you edit. Then set the row to `pass` with evidence
`fixed: <file:line>`.

## Step 7 — Summary

```
Audit complete.

Applied:  A fixes
Skipped:  S fix rows (still `fix` in the checklist)
Review:   R questions for the user

Checklist: <checklist-dir>
```

Add one line per remaining high-severity `fix` row, and list any file the
audit created (a new `.dockerignore`, say) so the user can review it.
