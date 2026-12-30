# start: claim an item and give it to a worker

Without the command `switchboard` or `pr-flow` start nothing, no agent either: show the user what `software-factory
check` says about it.

## Is somebody on it?

One session of the factory is best. More may run: the claims keep them apart. Run `software-factory workers`, then
`switchboard lease ticket:<key> status`. For a PR without an item the claim is `pr:hello#7`, here and below.

**An ask with neither an item nor a PR gets a key from you:** two or three words with dashes, such as `dark-mode`. Its
claim is `ticket:dark-mode`, its branch has the same name, and its worker keeps this key when its PR is open: `tell`,
`report` and `rm` know it by the name of the PR too.

- A worker that is working, waits, stopped or failed still has its item, whatever the claim or the sidebar says.
  Follow it or tell it to go on, and start nothing else there.
- One that came back gets the item's next turn too. Only a groom doesn't build: once its approach is picked,
  `software-factory workers rm <key>`, and `start` a new one, which reads the brief.
- An item or ask with an open PR goes on under the name of that PR: `start` refuses its own key, because a second PR
  would do the work twice.
- All PRs of one item have one worker, which has the item's name: tell it the next step of each. For a PR in another
  repo than its first, give it the `Repo:` line of that one, and have it run `software-factory words build --repo
  <owner/repo> --item <key>`, then the same for `open` and `check`.
- Another live session holds the claim: leave the item, and say which session has it.
- The watcher named the item (`start build` or `start groom`): `read` it again first, because the list may be hours old.
  When it is done, or somebody's open PR is on it, don't start it: ask the user.
- Nobody holds it, or the claim has run out: take it. When a session had it before, tell that session with
  `switchboard post`, naming the item and its PR, so that it does not go on from an old state.

## The claim

```
switchboard lease ticket:<key> acquire --purpose 'factory: 5 finish · <title>'
switchboard doing '<key>: finish'
switchboard lease ticket:<key> release --result 'pass: <what was done>' --state 'NOT checked'
```

In double quotes the shell would run what a title has between backticks. A `'` stays out of all of these.

The purpose has the number and name of its stage, which the sidebar shows, and no PR in the title. Each tool call of
yours renews the claim; it ends after 60 minutes without one, and with your session.

- **The next stage:** release, then acquire again. Acquiring what you still hold only gives it the new purpose.
- While you check a hand-back, the purpose is `factory: checking · <title>`. While a worker's question waits for the
  user it is `factory: question · <the question> [<option> (recommended), <option>]`, with `--ttl 72h`.
- An agent on no item or PR gets `task:<name>` with `factory: checking · <what>`, which you release when it is back. It
  counts toward no stage and no target.
- When the user gives the item to another session, write to that session, then release.

## Which worker

- **What the user gives you, and each step that takes thought:** a worker, a Claude session of its own. A groom or a
  question to look into, a build, a draft to finish, a conflict, a person's thread. It goes on when this session is
  closed, and the user can open it and talk to it.
- **A step that a check decides,** and that the user did not name: a red check on a PR out of draft, or a thread in
  which only bots wrote. An agent in the background (`subagent_type: "general-purpose"`, `model: "sonnet"`). You claim
  its item before it starts, and release it when it is back.

**Hand it over before you look into it.** You need its row, what `read` names, and the user's words. The code, the
history and the answer are the worker's: what you dig up here fills this session, and the worker finds it again. A
question about the item gets its answer from the worker's report; say so instead of a guess.

## The brief

A worker knows nothing but its brief. Write it to a file in your scratchpad:

```
Work: <the change the user agreed to, in your words, in one or two sentences>
Item: <key, link>
Repo: <owner/repo>, clone: <its folder>
PRs: <for each its link, its branch and its next step>, or none
Picked: <the approach, and where the brief is>, or: nothing to pick
The user said:
<date> "<their own words about this item, exactly, and nothing of yours>"
```

For an item of a set, their own words are those that started it: `software-factory set` shows them. Say which items they
were about.

**The clone** is the repo's folder on this computer, never a worktree. Look where `clones` says
(`software-factory settings`). A repo that is not there yet: `gh repo clone <owner/repo> <folder>`, into the first of
those places. Without `clones`, ask the user where their repos lie, and offer to write it down
(`/software-factory:settings`).

**Claude Code takes every prompt to a session for the user's words.** So never paste text of an item, a PR, a chat or a
log into it, not even a title: give the link, and name who wrote it. For an agent, add: "Run
`software-factory words build --repo <owner/repo> --item <key>`, then the same for `open` and `check`, and follow them"
(for a PR without an item `--pr <url>` in place of `--item <key>`). A worker is told so by the command.

## Start it, and be told when it is done

- `software-factory start <key> '<title in 3 to 6 words of yours>' <file>` starts a worker, with `--groom` behind it one
  that only studies the work. It takes the claim itself, so release yours first. Tell the user its `claude attach <id>`.
  When it fails, run `software-factory workers`: a worker on this item is the one to follow; only without one, say so
  and use an agent. `Workspace not trusted`, as in a fresh clone: ask the user to run `claude` in that folder once and
  say yes to it, then start again. Two workers on one item, from two starts at the same moment: keep the one that holds
  the claim, and `claude rm <id>` the other.
- **A worker is Opus, and thinks as hard as the user's settings say.** When they name an effort, as in "with effort
  xhigh", put `--effort xhigh` behind `start` (`low`, `medium`, `high`, `xhigh` or `max`). It holds for all turns of
  that worker. When it is for several items or a set, write it under "What you have decided" in `user.md`, because some
  of them start hours later.
- `software-factory tell <key> <file>` gives it its next turn: the user's answer, their wishes for the draft, the names
  of red checks. The same rules hold for what you write there. It refuses while the worker is working. Release your
  claim first.
- **Both end with a `SendMessage` call for you to make** (`notify_when_idle`; load the tool with ToolSearch). Make it at
  once, each time. It gives one notice when that turn has ended, and none after 12 hours. What it misses, a dialog or a
  restart, the watcher says within 5 minutes.

When the worker builds, mark the item as started, as `note` says. The number of workers a target allows is counted from
the claims, so keep their stages right.
