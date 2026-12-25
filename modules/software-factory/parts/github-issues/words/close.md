The merge has closed the issue when the PR says `Closes <key>` and went into the default branch. Look, and close it only
when it is still open and nothing is left to do:

```
gh issue view <number> --repo <owner/repo> --json state,stateReason
gh issue close <number> --repo <owner/repo> --reason completed
```

One that the user drops is closed with `--reason "not planned"`. GitHub asks for no points.
