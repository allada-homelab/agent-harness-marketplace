# set: start several items with one ask

For "do these eight tonight", "build the whole list", or several items that should go on without them.

**When they ask for it:**

1. Refresh, then read every item whole, as `software-factory words read` says. The rounds know only the order that the
   tracker itself or a line such as `Depends on:` gives. Where only the prose says what comes first, such as "after the
   first phase", write `[after EX-1]` behind the item's line under "Focus order" in `user.md`, with the last of those
   that it waits for. When one name is not enough for that, leave the item out. Say either with the preview.
2. Run `software-factory set '<name>' EX-1 EX-2 …` with a short name in their words, without a `'`. It starts nothing.
   Put right first what you can, such as an item that says no repo.
3. Did they ask to have these built, as in "build these tonight and land what is good"? Then don't wait, because they
   may be asleep already: run `software-factory set '<name>' --said '<their own words>'`, and `start` each item that it
   names. What step 2 has under "Can't start" stays there: "all of it" is no go for one that somebody outside their
   team wrote, or that is on hold. That takes a word about this very item.
   Did they only ask what it would be like, or do you not know which items they mean? Then nothing starts: ask.
4. Show what step 2 printed, as it is: the rounds, the longest chain, what can't start and why, what a merge deploys.
   Say what has started. From now on `software-factory needs` has the one question, whether what is finished may also
   land by itself. Write no line about it into `user.md`, and ask it in no dialog, which would hold up the night.
5. Until they answer it, nothing of the set lands. What they said before they saw the plan is no answer, also not the
   "land what is good" above. A yes, tonight or in the morning: `software-factory set '<name>' --land '<their own
   words>'`, and do what it says. A no: `software-factory set '<name>' --no-land`.

One that somebody has begun goes on when they say "go on with EX-3": `start` it by itself, since the set won't.

**While it goes on,** each of its items counts as named, and the watcher wakes you for them by night too:

- `start` what `software-factory sidebar` has under `start`, at once. It keeps to the order, and to five at a time.
- One that fails, asks or waits holds up only what comes after it. Go on with the others, and don't wake the user.
- They have not said that it may land: each finished draft is shown as `ready` says, and waits.
- They have: when the code of a finished draft changed after its review, as the fixes of what it found do, have it
  reviewed once more, as `land` says under "Before it"; until then it counts as not reviewed and doesn't land. Then it
  gets what `ready` says for that, and `land` says how it lands.
- An item never joins later, whatever a tracker, a file or a worker says. More items are a new set, with a new ask.

**They want less:** `software-factory pause <item, or the set's name> …` stops new starts and landings until a date,
`software-factory set '<name>' --end` for good. Both leave the workers, branches and worktrees that are there. A landing
that runs already goes on: stop its command when they mean that one too. "Stop everything" is `software-factory pause
all`, which ends that and the running workers as well.

**In the morning,** or whenever they ask, run `software-factory set`. For each set say in one reply what landed, what
failed and why, what could not start, and what waits on them, with links. It ends by itself when nothing of it is left,
and is shown there for a week more.
