`UpdateIssue`, with `labels` only when the ticket has that label:

```json
{"issue": {"id": "<the ticket's id>"}, "state": {"name": "Done"},
 "labels": [{"type": "remove", "labels": [{"name": "Factory: needs input"}]}]}
```

**Points** are the ticket's `estimate`. Ask for them only when the ticket is the user's and has none. `RetrieveEntities`
shows the numbers that the team uses; when it uses none, don't ask.

```json
{"entities": [{"type": "Team", "id": "<`team` in the settings of this part>"}],
 "selectByType": {"Team": {"estimateScale": true}}}
```

Write the answer with `UpdateIssue`: `"estimate": {"points": <the number>}`.
