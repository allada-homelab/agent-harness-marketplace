---
name: plugin-tuneup
description: Tunes up an installed plugin or skill, again and again. Reads its code, how it did in real session transcripts and the user journeys it should serve, proves each finding, lets the user decide with one recommendation each, delivers what they approve in small pull requests, and keeps a ledger so the next run checks the earlier fixes and does not bring back dropped ideas. Can also sweep one plugin or several for only bugs or only new features. Use only when the user asks to audit, analyze, improve, tune up, re-check or sweep a plugin or skill they use. Not for writing a new one, or for reviewing a pull request.
user-invocable: true
argument-hint: "<plugin | plugin/skill | path | all> [bugs | features] [quick | full]"
tags: [plugins, skills, quality, transcripts]
---

# plugin-tuneup

Make one plugin better, prove it, and leave a record that the next run starts from.
Arguments: $ARGUMENTS

The `plugin-tuneup` command holds the facts and the ledger. If it is not on
PATH, run `python3 <folder of this file>/tuneup.py` with the same arguments.
`plugin-tuneup --help` lists the commands. No target given: run
`plugin-tuneup status`. It lists the plugins that had a run and, by use, those
that had none. Recommend one, say why, and ask. One plugin at a time, except in
a sweep.

## Who decides

This skill looks and proposes. The user decides what is built. A run, a
finding or an earlier approval never allows an edit, a merge, a post, a ticket
or a deletion by itself: act on an item only after the user approved that item,
and on a merge only after they approved merging. The user's own instructions
(how they approve, how PRs are made, how reports look) win over this file.

Improve the plugin that exists. Propose a rewrite only when the user asks for
one, or as one item with what it would drop.

**You cannot ask the user** (you work for another agent), or they approved the
work beforehand: what your brief quotes them as approving is `approved`, with
those words as the reason, and you deliver it without stopping in step 4. The
rest stays `confirmed`: hand back the plan with its questions. If nothing was
approved, `finish` the run and end there: its open items stay in the ledger for
the user's answer. A run that is left open turns the next sweep away.

**There is an audit already:** `add` its findings with the place in it as
evidence, then go on at step 3. They need the same proof as your own. Do only
the passes that it left out.

## 1. Begin

```
plugin-tuneup begin <target> [--depth quick|full] [--only bugs|features]    what the user said, else leave it out
plugin-tuneup show <target>
plugin-tuneup evidence <target>
```

`begin` starts a run or goes on with an open one, and prints what the ledger
knows: shipped fixes nobody has judged yet, open items, settled items, the last
measures. Do not ask the user what is settled there, and do not bring it back
without new evidence. The same holds for the plugin's other ledgers that it
names, those of single skills or that of the whole plugin: read each with the
`status` command shown.

| Depth | When | What it does |
|---|---|---|
| `quick` | the default when there was a run before | what changed: shipped fixes, commits and sessions since the last run. No agents. As a first run: all passes, from what `show`, `evidence` and one reading of the source tell. |
| `full` | the default for a first run | all passes over the whole plugin; readers in parallel when it is too much to read in one go |

With `--only` it is a sweep: read `./references/sweeps.md` now, it says which
passes to do and what to add to them.

All go through all the steps below, and all stop for the user in step 4.

Say in two or three lines: target and version, run number and depth, what you
will read, and how many agents that takes. More than six agents: ask first.
Then go on. If almost nothing changed since the last run, say that and offer to
stop after step 2.

## 2. Look

Read `./references/analysis.md` and do its passes in this order:

1. **Earlier fixes in real use.** Every shipped item becomes `works`, `failed`,
   or stays `shipped` because no session has used it yet.
2. **The plugin itself.** Its code, its text for the model, its tests.
3. **Real use.** What failed, what was worked around, what the user corrected.
4. **Journeys.** Act as its product manager and designer: who uses it for what,
   walked from the first word to the end. This is where new features come from.
5. **Sharing.** What stops another person from using it. Skip this pass when
   the user says that nobody else will.

Record what you find at once, not at the end; a closed session loses the rest:

```
plugin-tuneup add <target> <bug|improvement|feature|journey|sharing> "<what goes wrong, for whom>" --evidence "<file:line or session>"
```

Also record one to three numbers that the fixes should move, so that the next
run can compare. Take them from `evidence` and count them the same way as last
time: for example, the failures of one command per 100 uses, or the sessions in
which the user had to step in.

```
plugin-tuneup measure <target> "<name>" <value> --how "<how counted>"
```

## 3. Confirm

A finding counts only after you saw it: the line in the source that causes it,
a command that shows it, or a session where it happened. For a feature or a
journey: a session in which somebody needed it, or the step that you walked. A
reader's report, a README and a name are not proof.

- Is it already fixed? Compare the version in the evidence with the source on
  the default branch and its history.
- Not true, works as meant, or plainly not worth a change:
  `set <target> <id> refuted --why "..."`, so that no later run reports it again.
- True: `set <target> <id> confirmed --evidence "..."`, each with its own proof.

## 4. Plan and ask

Read `./references/plan.md`. Attack the plan before the user sees it, then show
all of it: no limit on how many items, the best first, one recommendation each.
Stop and wait for the answer. Record each answer in the user's words:
`set <target> <id>... approved|dropped|later --why "<their words>"`.

"Nothing here is worth doing" is a good result. Say it when it is true.

## 5. Deliver what was approved

Read `./references/delivery.md`. Small pull requests in order, a test for each
fix that fails without it, a review in a fresh context when the change is
risky, and a check through the real entry point. Once a pull request is open,
record it: `set <target> <id> <its status> --pr <url>`. The item then counts as
built, and the next run asks about it. When users can install it:
`set <target> <id> shipped --version <the version that has it>`.

## 6. Close

1. `plugin-tuneup finish <target>`. It refuses while a finding is neither
   confirmed nor refuted.
2. Report, short: what changed for the user, what waits on them, what was not
   run or not checked, the numbers before and now, and when a re-run is worth
   it (after about a week of use on the new version, or a set number of uses).

Decisions and merges that come later are recorded with `set`, also between runs.
