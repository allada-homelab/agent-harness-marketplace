# The plan and the questions

## Attack it first

With more than about five items, write the plan to `plan.md` in the run folder.
Then argue against it, once, before the user sees it:

- What makes this useless or annoying the second time it runs?
- Which item fixes a problem that happened once? Which one adds a step to every
  use for a rare case?
- Does it slow down normal work? A check belongs where the result is final, not
  in each step on the way there.
- Which part could a smaller change, a removal or an existing tool do?
- What does it depend on that nobody checked? Check it now.
- What works today that this would break? Who still uses the old way: running
  sessions, installed copies, saved files, other plugins?

Change the plan with what you found, and tell the user in one or two lines what
that was. Do not add it as a list of risks.

## Show it

All confirmed items, best first, in these groups. Leave out empty ones.

1. **Bugs**: it does not do what it says.
2. **Improvements**: it works, but costs the user time or attention, or stops
   another person from using it.
3. **New features**: a journey that is missing, named.
4. **Changes to what it may do or let through**: a check that becomes looser, a
   step it takes without asking. A bug fix that does this belongs here too.
5. **Leave as it is**: what looked wrong and is not, and what works well.
6. **Not now**: worth it later, and what would make it so.

One line each: `T4 · <what changes for the user> · <how often, on which version,
or which journey> · <small, medium or large>`. Keep the proof in the ledger and
the notes; give it when asked.

## Ask

Ask only what the user must decide, and what the ledger does not answer. An
approval can cover many items: "all bugs, T1 to T6: yes (recommended)" is one
question. Give an item its own question when it adds a feature, removes
something, changes what the plugin may do, or is hard to undo.

For each question: what happens if yes, what it costs, how to undo it, and
exactly one recommendation. Put a numbered list of short answers at the end, so
that the user can answer in one line. How things are built (names, order,
layout) is not a question: choose, and say what you chose.

An item without an answer stays `confirmed`. No answer is not a yes.
