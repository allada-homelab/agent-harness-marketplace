Search the open tickets with `SearchEntities`, as the step `groom` says. When none covers it, `CreateIssue`:

```json
{"title": "<the title>", "description": "<the text>", "team": {"key": "<`team` in the settings of this part>"},
 "assignee": {"id": "<the user's id, which GetCurrentUser gives>"}, "state": {"type": "backlog"},
 "relationships": [{"isRelatedTo": "<the id of the ticket it was found on>"}]}
```

For an ask of the user's that starts now, leave out `state` and `relationships`.
