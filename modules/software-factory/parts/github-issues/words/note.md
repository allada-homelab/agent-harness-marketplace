`gh` writes with the user's account. In a public repo everybody can read a note, and each older version of it: leave out
what is not meant for them.

**A note** is a comment on the issue. Look first which ones are there; those of the user's own login count:

```
gh api repos/<owner/repo>/issues/<number>/comments --paginate \
  --jq '.[] | select(.body | startswith("**Factory ")) | [.id, .user.login, (.body | split("\n")[0])] | @tsv'
```

Change one with its id, which replaces its whole text. Only when there is none yet, add it:

```
gh api --method PATCH repos/<owner/repo>/issues/comments/<id> -F body=@<file>
gh issue comment <number> --repo <owner/repo> --body-file <file>
```

**The marks** need no label: the board reads them off the first lines of the two notes. `picked` is the
`Picked: <letter> (<date>)` that ends the first line of the brief. For `asks` the first line of the status note is
`**Factory status** · asks`, and `**Factory status**` again once the user has answered.

**The status:** only when work starts. GitHub moves it on by itself with the PR, and to done with the merge.

```
gh api --method PATCH repos/<owner/repo>/issues/<number> -f status="In progress"
```

**New text for an issue without code** replaces the whole old text, so send the user's own words along:
`gh issue edit <number> --repo <owner/repo> --body-file <file>`.
