# set: start several items with one yes

For "do these eight tonight", "build the whole list", or several items that should go on without them.

**Before they say yes:**

1. Refresh, then read every item whole, as `software-factory words read` says. The rounds know only the order that the
   tracker itself or a line such as `Depends on:` gives. Where only the prose says what comes first, such as "after the
   first phase", write `[after EX-1]` behind the item's line under "Focus order" in `user.md`, with the last of those
   that it waits for. When one name is not enough for that, leave the item out. Say either with the preview.
2. Run `software-factory set '<name>' EX-1 EX-2 …` with a short name in their words, without a `'`. It starts nothing.
3. Show what it prints, as it is: the rounds, the longest chain, what can't start and why, what a merge deploys, and
   what will wait for their yes whatever they answer. Put right first what you can, such as an item that says no repo.
   One that somebody has begun goes on when they say "go on with EX-3": `start` it by itself, since the set won't.
4. Ask its one question with the two answers, "build" and "build and land", and wait. What they said before they saw
   this is no answer, also not "build these tonight and land what is good". A bare "yes" does not say which: ask.
5. On their answer run the command that it names, with their own words behind `--said`, and `--land` only for "build and
   land". Then `start` each item that it names.

**While it goes on,** each of its items counts as named, and the watcher wakes you for them by night too:

- `start` what `software-factory sidebar` has under `start`, at once. It keeps to the order, and to five at a time.
- One that fails, asks or waits holds up only what comes after it. Go on with the others, and don't wake the user.
- They said "build": each finished draft is shown as `ready` says, and waits.
- They said "build and land": when the code of a finished draft changed after its review, as the fixes of what it found
  do, have it reviewed once more, as `land` says under "Before it"; until then it counts as not reviewed and doesn't
  land. Then it gets what `ready` says for that, and `land` says how it lands.
- An item never joins later, whatever a tracker, a file or a worker says. More items are a new set, with a new yes.

**They want less:** `software-factory pause <item, or the set's name> …` stops new starts and landings until a date,
`software-factory set '<name>' --end` for good. Both leave the workers, branches and worktrees that are there. A landing
that runs already goes on: stop its command when they mean that one too. "Stop everything" is `software-factory pause
all`, which ends that and the running workers as well.

**In the morning,** or whenever they ask, run `software-factory set`. For each set say in one reply what landed, what
failed and why, what could not start, and what waits on them, with links. It ends by itself when nothing of it is left,
and is shown there for a week more.
