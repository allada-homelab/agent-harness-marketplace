**Around the issue:** its `parent`, `subIssues`, `blockedBy` and `milestone` come with the step `read`. Read the parent
too, and list what else is open in the milestone, as `read` shows.

**Issues and PRs of anyone,** open and closed, once for each query. Write the words without quotes: in quotes `gh` looks
for exactly that sentence. So they are of letters, digits and dashes only: the shell takes other signs for its own.
`--owner <owner>` in place of `--repo` searches all of their repos.

```
gh search issues <words of the query> --repo <owner/repo> --include-prs --limit 20 \
  --json number,title,state,isPullRequest,url
```

To find issues that say the same in other words, put `--search-type hybrid` in place of `--include-prs`.

**An issue with no code:** what only agents need goes at the end of its new text, between `<details><summary>Agent
notes</summary>` and `</details>`, with an empty line after the first.
