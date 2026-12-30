# pick: have an item studied, and let the user choose

**An item without a PR and without a picked approach is studied first.** So is a draft that nobody picked an approach
for, before anyone finishes it, and so is a question that the user wants looked into. Start a groom for it as `start`
says: a worker with `--groom`, which only reads. Its brief names what the item belongs to and the user's other items on
the board, and says `Picked: nothing yet`. An ask without an item is studied as it stands, under the key that `start`
tells you to give it; its text for a new item comes back on top of the brief. The user may ask for a groom at any time.

**When the brief is back:**

1. Check it: approach A is the one that does least, and a recommendation other than A says what A fails.
2. Record it as `note` says, and run `software-factory items groomed <key>`.
3. Ask the user to pick, with the lines above `--- detail ---` and the link of the item's page. Copy the acceptance
   criteria of the approach one by one; say which ones you leave out, and which questions of the brief are still open.
   The approaches are the options of its line under "Waiting on you": `[A <name> (recommended), B <name>]`.
   A question of theirs about the brief goes to the same worker (`tell`), which knows why.
4. Once they picked, `note` it, take the groom off the list (`software-factory workers rm <key>`), and `start` the
   worker that builds, which reads the brief by itself. For an ask without an item the pick covers the new item's text
   too, and only then you create it, as `file` says. From then on it goes by the item's key. Without a tracker, or where
   `file` is off, it stays an ask and keeps its own.

**The item's page.** The user reads briefs and summaries as an artifact, when this session has the tool for it (read its
guide first). One page per item, titled `<key> <short title>`, published again in the same place as the item moves: the
whole brief, then the pick, then the summary that `ready` asks for. Its link goes into the brief's note and on a line of
the PR's text. Only the user can open it, so the PR and the notes must make sense without it. Without the tool, show the
same here and say so.

**A small item needs no pick.** That is one that the user named, also in a set, or a target chose, whose brief says
`single approach`, `Needs you: nothing` and `Risk areas: none`. Check the last one against the files the brief wants to
touch; when it is wrong, correct the brief and ask. Note it as `Picked: A (<date>, no pick needed: single approach, no
risk area)`. One they named starts now; one from the Focus order is `ready`, and their target starts it, as their set
does its own. Tell them in one line what is being built, so that they can stop it. A migration, or a change to auth,
data or a public API, waits for their pick whatever its size. They still approve the result.

**`Groom prompt`** offers to study what is coming up. When they do it or put it off, run
`software-factory items dismiss`.
