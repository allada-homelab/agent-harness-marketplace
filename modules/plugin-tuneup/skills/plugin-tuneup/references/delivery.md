# Delivery

Only approved items. Follow the repository's own rules for branches, versions,
checks and pull requests. If the user has a plugin for that (such as pr-flow),
load its skill before the first command and follow it: it has steps that its
`--help` does not tell.

## The pull requests

- Order: bugs first, then what other items need, then the rest. Each one small,
  and right on its own if the later ones never come, or if it is reverted.
- Stay on the approved items. A new finding on the way goes in the ledger with
  `add`; a change to an approved item goes back to the user before you build it.
- Replacing something: list in the pull request what the old way guaranteed,
  and whether each point is kept or dropped.
- Public repository: read the text and the diff for private names, paths and
  session content before you push.

## Proof

1. **Reproduce first**, the way the user meets it. Then the test, then the fix.
2. **A test counts only if it fails without the fix.** Put the bug back, one at
   a time, and see the test fail.
3. **Text for the model needs a trial too.** Give the changed text and a real
   request to a fresh agent that knows nothing else, in a safe copy. What it
   gets wrong or asks is a finding. A subagent that is told which files to read
   will do. A new session of the whole harness also loads everything else the
   user has installed, which can hide the effect or be too much to start.
4. **A hook or a guard: replay real calls.** Take some hundred real commands or
   edits from the sessions, give them to the old and the new version, and read
   every case where the two differ. If it judges shell commands, compare with
   what the real shell does. Time both in turns (old, new, old, new): on a busy
   machine a single timing can be off by ten times.
5. **A fresh review for risky changes:** anything that merges, deletes, locks,
   sends, runs without the user, or changes saved data. The reviewer gets the
   code and the goal, not your opinion. Check each of its findings in the code
   before you change anything, and have the fixes checked again: a repair is
   new code. Say so if there was no such review.
6. **Run it for real** through the command, skill or hook that the user meets,
   not the function below it.
7. Full checks once, on the commit that is to be merged. While building, run
   the tests of the part you change.

## Until it reaches the user

Merged is not in use. Update the installed plugin the way the user's setup does
it, check the version that is installed now, and tell the user when running
sessions must reload plugins or start again. Record the version with
`set <id> shipped`, because the next run judges the fix only in sessions that
loaded it. If merging or updating needs the user, say so and leave the item as
it is, with its `--pr`.
