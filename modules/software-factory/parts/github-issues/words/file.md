Search the open issues as the step `groom` says. When none covers it:

```
gh issue create --repo <owner/repo> --title '<the title>' --body-file <file>
```

No `'` and no backtick in the title: the shell would take them for its own.

The last line of its text names the one it was found on, `Found on octocat/hello#12`: GitHub then shows each on the
other. It stands in the backlog by itself. In a public repo everybody can read it, so name no private repo there.

For an ask of the user's that starts now, add `--assignee @me`. When it has to wait for another issue, add
`--blocked-by <its number or link>`; when it is a part of one, `--parent <its number or link>`.
