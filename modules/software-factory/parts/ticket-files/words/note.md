A ticket file has no comments and no marks, and it changes only in a PR. So write none of this into the repo:

- **The brief and the status note** go into a file of your own, `~/.local/state/software-factory/notes/<key>.md`, each
  below its first line. The line `Picked:` of a worker's brief names that file.
- **`asks` and `picked`** have no mark here. While the ticket waits for the user, its line under "Waiting on you" says
  so. Once they picked an approach, or answered its question or its box `[?]`, write their words under "What you have
  decided" and run `software-factory items picked <key>`: from then on the board has it as ready. A small one that
  needs no pick, as `pick` says, gets it too. Never run it for what only you or a file recommends.
- **The status** changes with the PR that does the work, as the step `build` says. Nothing marks it as started.
