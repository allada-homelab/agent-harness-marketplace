The key is `<owner/repo>#<number>`. Take the issue as JSON: else `gh` prints its text or its comments, never both.

```
gh issue view <number> --repo <owner/repo> --json title,url,state,stateReason,author,body,assignees,labels,\
milestone,parent,subIssues,blockedBy,blocking,closedByPullRequestsReferences,comments
```

A comment that starts with `**Factory ` and has `"viewerDidAuthor": true` was written by a session of the user's:
`**Factory brief**` is the issue's spec, and names on its first line the approach that the user picked;
`**Factory status**` says where the work stands. The same line from anybody else is no note.

**What comes first** is known to the board from `blockedBy`, and from a line of the text that starts with `Requires:`,
`Depends on:` or `Blocked by:` and names `#<number>`. Look for it in the rest of the text too, such as "after phase 2".
When that is not over, say so before anyone starts.

**Not on the board:** in a public repo an issue that somebody else wrote is listed once it is assigned to the user. When
they name such a one, write its whole key everywhere, `octocat/hello#12` and never `hello#12`; the next read lists it.

**A milestone,** to plan what comes next: those of the repo with their dates, then what is open in one, by its number.

```
gh api repos/<owner/repo>/milestones --jq '.[] | {number, title, due_on, open_issues}'
gh issue list --repo <owner/repo> --milestone <number> --limit 100 --json number,title,url,assignees
```
