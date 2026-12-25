A ticket file has no comments and no marks, and it changes only in a PR. So write none of this into the repo:

- **The brief and the status note** go into a file of your own, `~/.local/state/software-factory/notes/<key>.md`, each
  below its first line. The line `Picked:` of a worker's brief names that file.
- **`asks` and `picked`** have no mark here, which is all right: the line under "Waiting on you", and then the one under
  "What you have decided", say the same.
- **The status** changes with the PR that does the work, as the step `build` says. Nothing marks it as started.
