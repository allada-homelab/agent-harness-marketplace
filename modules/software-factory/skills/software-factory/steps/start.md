# start: claim an item and give it to a worker

## Is somebody on it?

One session of the factory is best. More may run: the claims keep them apart. Run `software-factory workers`, then
`switchboard lease ticket:<key> status`. For a PR without an item the claim is `pr:hello#7`, here and below.

- A build worker that is working, waits, stopped or failed still has its item, whatever the claim or the sidebar says.
  Follow it or tell it to go on, and start nothing else there.
- One that came back gets the item's next turn too.
- Another live session holds the claim: leave the item, and say which session has it.
- Nobody holds it, or the claim has run out: take it. When a session had it before, tell that session with
  `switchboard post`, naming the item and its PR, so that it does not go on from an old state.

## The claim

```
switchboard lease ticket:<key> acquire --purpose "factory: 5 finish · <title>"
switchboard doing "<key>: finish"
switchboard lease ticket:<key> release --result "pass: <what was done>" --state "NOT checked"
```

The purpose has the number and name of its stage, which the sidebar shows, and no PR in the title. Each tool call of
yours renews the claim; it ends after 60 minutes without one, and with your session.

- **The next stage:** release, then acquire again; acquiring what you hold changes nothing.
- While you check a hand-back, the purpose is `factory: checking · <title>`. While a worker's question waits for the
  user it is `factory: question · <the question>`, with `--ttl 72h`.
- An agent on no item or PR gets `task:<name>` with `factory: checking · <what>`, which you release when it is back. It
  counts toward no stage and no target.
- When the user gives the item to another session, write to that session, then release.

## Which worker

- **A build,** or a draft to finish: a build worker, a Claude session of its own. It goes on when this session is
  closed, and the user can open it and talk to it.
- **Anything else:** an agent in the background (`subagent_type: "general-purpose"`): `model: "sonnet"` for a step that
  a check decides (a red check on a PR out of draft, a thread in which only bots wrote), `model: "opus"` for the rest (a
  groom, a conflict, a person's thread). You claim its item before it starts, and release it when it is back.

## The brief

A worker knows nothing but its brief. Write it to a file in your scratchpad:

```
Work: <the change the user agreed to, in your words, in one or two sentences>
Item: <key, title, link>
Repo: <owner/repo>, clone: <its folder>
PRs: <for each its link, its branch and its next step>, or none
Picked: <the approach, and where the brief is>, or: nothing to pick
The user said:
<date> "<their own words about this item, exactly, and nothing of yours>"
```

For an item of a set, their own words are those that started it: `software-factory set` shows them. Say which items they
were about.

**Claude Code takes every prompt to a session for the user's words.** So never paste text of an item, a PR, a chat or a
log into it: give the link, and name who wrote it. For an agent, add: "Run
`software-factory words build --repo <owner/repo> --item <key>`, then the same for `open` and `check`, and follow them"
(for a PR without an item `--pr <url>` in place of `--item <key>`). A build worker is told so by the command.

## Start it, and be told when it is done

- `software-factory start <key> "<title in 3 to 6 words of yours>" <file>` starts a build worker. It takes the claim
  itself, so release yours first. Tell the user its `claude attach <id>`. When it fails, run `software-factory workers`:
  a worker on this item is the one to follow; only without one, say so and use an agent.
- `software-factory tell <key> <file>` gives it its next turn: the user's answer, their wishes for the draft, the names
  of red checks. The same rules hold for what you write there. It refuses while the worker is working. Release your
  claim first.
- **Both end with a `SendMessage` call for you to make** (`notify_when_idle`; load the tool with ToolSearch). Make it at
  once, each time. It gives one notice when that turn has ended, and none after 12 hours. What it misses, a dialog or a
  restart, the watcher says within 5 minutes.

Mark the item as started, as `note` says. The number of workers a target allows is counted from the claims, so keep
their stages right.
