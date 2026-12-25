**Around the ticket:** read it as the step `read` says, then the open tickets of its project with `ListIssues`:

```json
{"view": {"type": "Project", "projectId": "<the project's id>"}, "limit": 50,
 "filter": {"statusType": {"$not": ["completed", "canceled", "duplicate"]}},
 "select": {"identifier": true, "title": true, "status": true}}
```

**Items and PRs of anyone:** `SearchEntities` finds the open and the finished ones, once as below and once for PRs:
`"PullRequest"` in both places, without `identifier`.

```json
{"entityType": "Issue", "queries": ["<the symptom>", "<the component>", "<the error text>"],
 "selectByType": {"Issue": {"identifier": true, "title": true, "status": true, "url": true}}}
```

**A ticket with no code:** what only agents need goes at the end of its new text, in a section that Linear folds: a line
`>>> Agent notes`, the notes, and a line `>>>`.
