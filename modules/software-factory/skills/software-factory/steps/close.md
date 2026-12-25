# close: what is owed once an item's PR has merged

Without asking, for each item they named:

1. Mark the item done, and run `software-factory items done <key>`, so that the sidebar drops it now and what waits for
   it is free. Add `**What shipped**` to its status note: the merge commit, what changed in a sentence, and what was
   left out, with its items.
2. When the tracker wants a number for it, such as points, ask after it is done; nothing waits for that. The line under
   "Waiting on you" is `- <key>: <title> · set points? (recommended 2: <why>) [points 1,2,3,5] | <link> (since <date>)`,
   which the sidebar draws with a button for each. On "set <key> to 2 points" write it to the item; on "skip points for
   <key>" add `Points: skipped` to What shipped. Then take the line out.
3. `software-factory workers rm <key>`, if it had a build worker, by the name that `software-factory workers` gives it.
   Then `pr-flow teardown <branch>` from the clone, for each worktree that the factory made for it, also those for
   trying it out. What it refuses to remove goes to the user as an ask; never force it.
4. Take off `asks`, and release the claim. An ask without an item has neither 1 nor 2: delete its file, its lines in
   `user.md` and each `[after <key>]` there.
5. **The gaps that the user has not answered:** each `Gap beside <key>:` line that was asked before the merge becomes an
   item, as `file` says, when that may go alone here. Take the line out, and name each new item in your reply, so that
   they can drop or start it. One asked at the merge or after it waits for them.
6. **It fixed a bug: look for the same one elsewhere.** An agent that only reads (`model: "sonnet"`, no claim) gets the
   merged change and searches the default branch for the same mistake: the pattern the fix removed, other callers of the
   same function, copies of the same code. It returns only the places it confirmed by reading the path that reaches
   them, each with `file:line`, what goes wrong there, and an open item that covers it, if there is one. Ask about the
   rest as `gap` says. Nothing found is half a sentence in your reply.

7. **"Still to do" in the watcher's line** are steps `Then:` of that pull request. Do one only when the user tells you
   to, and tick it off once it is done: `software-factory done octocat/hello#7`.

Something shared on this computer that still runs is not part of it: stopping it stays the user's.
