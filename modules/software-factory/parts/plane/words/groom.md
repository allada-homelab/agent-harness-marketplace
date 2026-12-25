**Around the item:** read its `parent`, if it has one, by its id. Then the items of its project, 100 a page: while
`next_page_results` is true, ask again with `&cursor=` and the `next_cursor`.

```
curl -sS -H @"$HOME/.config/plane/read-key" \
  '<api>/projects/<project>/work-items/?per_page=100&expand=state&fields=id,sequence_id,name,parent,state'
```

**Items of anyone,** open and done: Plane searches the titles only, for exactly the words you give it, in their order.
So ask for one telling word at a time. It does not find archived items.

```
curl -sS -G -H @"$HOME/.config/plane/read-key" '<api>/work-items/search/' -d limit=20 --data-urlencode 'search=<word>'
```

**PRs of anyone** are not in Plane: `gh search prs "<words of the query>" --repo <owner/repo>`.

**An item with no code:** what only agents need goes at the end of its new text, under a heading `Agent notes`.
