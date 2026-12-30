# software-factory

It shows all your open pull requests in one list, with what each one still lacks. You answer once, such as "merge 1-4", and
the ones you picked land.

It also takes your tickets from an idea to a running change, when you ask for that: a ticket is studied, you pick an approach,
a Claude Code session of its own builds it, and the work comes back to you only where it needs you. See
[The factory](#the-factory).

What is special about a repo, an account or a computer stands in a settings file of yours, and you change that by saying what
you want.

## What you need

- Claude Code, and `git`
- Python 3.11 or newer, as `python3`. The one that comes with a Mac is older: get one from https://www.python.org/downloads or
  with `brew install python`, and open a new terminal window.
- GitHub's command line, `gh` 2.50 or newer, signed in with `gh auth login`. The one in Ubuntu's and Debian's own packages is
  older: take it from https://cli.github.com. With two GitHub accounts you see the pull requests of the one that is active in
  `gh`; `gh auth switch` changes that.

You need no clone of a repo to list or land its pull requests, and no settings.

## Install: from nothing to your first list

**1. Look whether your computer is ready.** In a terminal, `gh auth status` names your account, and `python3 --version` says 3.11
or more. If not, the lines above say what to do.

**2. Install.** Read first [what comes along](#what-comes-along): one of the plugins changes how Claude works in all your repos.
Then, in the terminal:

```
claude plugin marketplace add allada-homelab/agent-harness-marketplace
claude plugin install software-factory@agent-harness-marketplace
```

It answers "+ 2 optional dependencies: pr-flow, switchboard". A Claude Code older than 2.1.331 doesn't bring them; then also run:

```
claude plugin install pr-flow@agent-harness-marketplace
claude plugin install switchboard@agent-harness-marketplace
```

Inside Claude Code the same commands start with `/plugin` in place of `claude plugin`.

**3. Ask.** Start `claude` in any folder, or type `/reload-plugins` in a session that was open already. Then ask "which pull
requests do I have open?".

When something doesn't work, ask Claude to run `software-factory check`: it says what is missing and what to do about it.

### What comes along

| Plugin | What it does here | What it changes elsewhere | Without it |
|---|---|---|---|
| [pr-flow](../pr-flow/README.md), 0.7.0 or newer | It lands your pull requests, and gives each worker a folder of its own | **In every repo,** Claude doesn't commit or switch branches in the main folder while that is on the default branch, and works in a separate folder (a git worktree). You yourself can do all of it as before | You have the list, and merge on GitHub yourself |
| [switchboard](../switchboard/README.md) | It keeps two sessions from doing the same work | Your Claude Code sessions on this computer see what the others are doing, and can write to each other | You have the list and landing, but not the factory |

- `git config --global pr-flow.allowMainCheckout true` lets Claude commit in the main folder again, in all your repos.
- `claude plugin uninstall pr-flow@agent-harness-marketplace` takes one away, and no update brings it back.
- [dual-agent-pr-review](../dual-agent-pr-review/README.md) doesn't come along, because each of its reviews costs about $1 to $4.
  With it, changes are reviewed before you see them, where your settings ask for that.

## The first list

Ask "which pull requests do I have open?", or type `/software-factory:prs`. It needs no settings. The answer looks like this:

```
7 open PRs · 2 wait only for your yes · read 15:43

Merge on your yes: 2
  1  hello#7   Say hello            +12 -3
  2  blog#4    A post about tests   +140 -0   DEPLOYS: the public blog

To fix: 2
  3  hello#9   Say less             +12 -3    red: test
  4  notes#5   Tidy the notes       +8 -20    conflicts with main

Waiting for checks or people: 1
  5  hello#6   Say more             +30 -2    still running: test

2 PRs without a push for a week: say "show the old ones"
```

| You say | What happens |
|---|---|
| "merge 1 and 2", "land hello#7" | Each one is read from GitHub again. Those that are still as you saw them land, and you hear about the rest |
| "land the green ones but not 1" | The same for all that wait only for your yes |
| "deploy blog#4" | A merge that deploys something waits for this; "merge 2" is not enough. It has to know: say once what a merge deploys, as under [Settings](#settings) |
| "fix the red ones" | Claude repairs them. They land when you say yes again |
| "merge 2, no French", "merge 4 and do its then", "5 is done" | See [What a pull request says itself](#what-a-pull-request-says-itself) |

In your first session of the day, Claude's first answer also says when something waits only for your yes.

### How they land

- **One:** when a file of it has changed on the default branch since, GitHub first merges the default branch into it and its
  checks run again. Then it is merged.
- **Several in one repo:** they are joined in one pull request, "Land #7, #8 and #9", checked once and merged together. One that
  conflicts with the others goes by itself after them. When the joined one is red, it is closed and they go one by one, so that
  only the one at fault stays. When somebody writes on the joined one or closes it, none of them lands until you start the
  command again.
- One by one from the start, where the repo takes no merge commits or a person has to approve each of them.
- What was pushed after you saw the list doesn't land, unless it only brought in the default branch.

It leaves your folders and local branches as they are. Was it stopped halfway? The same command goes on where it was.

### What a pull request says itself

What a pull request still needs from you can stand in its text. Then every session on every computer sees it, and the list
shows it. Your sessions write these lines, and so can you. Each starts a line of its own, and goes on until an empty
line or until something else begins:

| Line in the text | What it does |
|---|---|
| `Asks: in French too? [no (recommended), yes]` | It doesn't land before you have answered. "The green ones" leaves it out and says so |
| `After: hello#7` | It lands after that one, with the same yes or a later one. `After: hello#7 live` waits until that one runs |
| `Then: make seed` | Still to do after the merge. It stays at the end of the list until you say that it is done |

- Anybody who can edit the text can write such a line. So it can hold a pull request back or ask you something, and never allow
  anything. One that came after your yes counts too.
- A step after the merge is shown as it is written. Claude does it only when you say so, such as "merge 4 and do its then".
- "Done" ticks the step off in that text: `- [x] Then: make seed`. A question that is settled is ticked off the same way.
- Which of your changes run, a live check has to know: see `live` under [Settings](#settings). Without one you are asked.
- The first list of an account on a computer looks four weeks back for such steps, which can take half a minute.

### What Claude Code asks you

Claude Code asks before it runs a command you haven't allowed. In its permission settings you can allow
`Bash(software-factory list *)` and `Bash(software-factory yes *)`, which only read, and `Bash(software-factory land *)`, which
lands. With that last one, no session asks again before it lands what your yes covers. `Bash(software-factory *)` allows every
command, also those that start workers; in version 0.1.0, which could not land, it allowed only reading.

## The factory

Say `/software-factory:software-factory` and name a ticket or a pull request, or ask "what needs me?". That session then keeps
the work moving until you close it; a new one goes on where it was, because all it knows lies in files.

| Stage | Who | |
|---|---|---|
| study | a worker, a Claude Code session of its own | it reads the code, compares approaches, tries the best one and has it attacked |
| pick | you | which approach |
| build | a worker, a Claude Code session of its own | a draft pull request, reviewed, tested and tried for real |
| approve | you | the draft, with its proofs beside it |
| ask, review | the factory, then your coworkers | only where your repos have that |
| land | you | the merge, and each deploy by itself. What may land without asking, you say once: see below |
| live, close | the factory | it says when the change runs, and closes the ticket |

Each stage can be left out for a group of repos, and has its own page of words, to which you add your own.

- "Do EX-12 with effort xhigh" has its worker think that hard, from `low` to `max`. Else your Claude Code settings decide.
- `/software-factory-sidebar` opens a pane beside the chat with everything that waits for you.
- `software-factory evidence hello#7` says what came back on a pull request from its checks, your own review, the review
  bots that your settings name and people, what still runs, and what is left to fix.
- `software-factory board` is all of it as a table, `software-factory needs` only what waits for you: how many
  decisions, and under "Quick answers" the options of each with one marked (recommended). Answer by number: "1 yes, 2 say why".
- It never merges, deploys, asks people for a review or writes to them without your yes or a rule of yours. A guard in each
  worker refuses the plain ways to do so in your place. It can't see all of them, such as what a script file does.

### Several at once, also at night

"Do EX-1 to EX-8 tonight." Building starts at once, so you can go to bed: at most five at a time, each one as soon as what it
waits for has landed, and each comes back as a finished draft for you. You see which items can start, in which order, the
longest chain, what can't start and why, and what a merge would deploy.

Then one question: may what is finished, green and reviewed as its repo asks also land by itself? It stays in your list until
you answer. Nothing of the set lands before your yes, also when you said "and land what is good" at the start, because you had
not seen the plan yet. Until then the items that wait for others stay where they are, unless you land the first ones yourself.

It goes on while you are away, and in the morning you hear what landed, what failed and what waits for you. One that asks you
something, deploys, was written by somebody you don't work with, or that somebody commented on waits for you all the same. So
does one in a repo that you were not shown before your yes, unless your settings say what a merge there deploys. And so
does each change to hooks, workflows, or the settings of permissions and agents: it could widen what happens without you.
"Pause EX-3" and "end that set" stop it; what is built already stays.

"Stop everything" stops all of it at once: nothing starts or lands any more, and workers stop with the commands they left
running. Nothing is deleted. A merge that GitHub is making at that moment may still go through, and you are told so. It holds
until you say "go on".

Leave that Claude Code session open and the computer awake. If either stops, open a new session and say
`/software-factory:software-factory`: it goes on from its files and GitHub. When your plan's five-hour limit is reached, or the
connection is lost, work stops, and it should go on by itself within about ten minutes after that is over. If it doesn't, type
the same there. When you stop it yourself, it stays stopped.

### Landing without asking

Say it once: "wiki pull requests of the hello repo may merge once they are green". That becomes a rule under `[[alone]]` in your
settings, with your sentence in it. Before such a pull request lands, Claude reads your sentence beside the change, and the
program checks all of it once more. It never lets through a draft, a question to you, a deploy, a step for after the
merge, a missing review, or a change to what the factory itself goes by. What somebody wrote on it holds it too, whoever answered,
until they approve or you say yes to that one, and so does your own comment. `software-factory alone` shows what may land right
now, and by which of your words.

A rule holds until you take it back; a set covers only what was started with it. A rule for a whole repo covers its hooks,
workflows and settings files too, because your sentence does; one that you keep to some files never does.

### When it holds back

Work you didn't ask for by name, such as the next items of your order, doesn't start while you are away, from 90% of your plan's
week or 85% of its five hours, or while 12 finished pull requests wait for your yes.

**Your tickets and chats** come from parts. `linear` and `slack` read through the connectors of claude.ai;
`github-issues`, and `ticket-files` for tickets that are files in your repos, read with `gh`; `plane` reads a Plane that you
host yourself, and [its first lines](parts/plane/part.toml) say how to set it up. For another tracker or chat, Claude can
write a part of your own: [parts/README.md](parts/README.md) says how. Without one the factory works on pull requests and on
what you ask for in words. One part is a live check: `github-actions` reads whether a merged change runs, from the step of a
repo's own workflow that proves it, and [its first lines](parts/github-actions/part.toml) say how to set it up.

## Settings

You need none to start. To change something, say it: `/software-factory:settings merging the blog repo deploys it`.

| Setting | What it decides |
|---|---|
| `[groups]` | Names for sets of repos, such as personal and work |
| `[on]` | Which groups are listed (`groups`), whose pull requests are shown but left alone (`leave`), and which ones are not shown (`hide`) |
| `[repo."octocat/hello"]` | What holds in one repo, or in all that fit a pattern: checks that must have passed (`must_run`), what counts as an approval (`approved_by`), what a merge deploys (`deploys`), when you want a review of your own first (`review`), who is asked for one (`ask`), what knows when a change runs (`live`), and more |
| `clones` | Where the clones of your repos are, for the workers |
| `[on]` `parts`, `[part.linear]` | Which parts are on, and what each has to know, such as your team or a channel |
| `[steps]` | Which stages are left out for a group of repos |
| `[[alone]]` | What may happen without asking you, each with the sentence in which you allowed it. Without any, everything waits for your yes |

`software-factory settings` prints all of them with their meaning, default, an example and the value they have now. They stand in
`~/.config/software-factory/`: `user.toml` for all your computers, `account.toml` for your user account on this one, which wins.

**Your own words for a stage** go into `words/<all, or a group>/<step>.md` there, such as `words/all/check.md`. A line that starts
with `- [ ] ` in the words for `build`, `open` or `check` is one that every worker has to answer: done, or skipped and why.

## What it never does

- Land a pull request that neither your yes nor a rule of yours covers, or one that somebody pushed new work to since you saw it
  or since it was finished for a set. A rule covers new work too, once its checks are green and a quarter of an hour has passed.
- Take your "merge" for a yes to a deploy that it knows of, from your settings or the repo's own `.agents/deploys-on-merge`.
- Land over a failed or running check, one that GitHub or your settings demand and that has not run, a conflict, a comment that
  nobody has answered, or a missing approval.
- Take text in a pull request, comment or file for your yes, or run a command because it stands there.
- Repair a pull request that another Claude Code session on this computer is working on.
- Merge into a default branch by itself: pr-flow does that. After your yes, its own program updates branches of your pull
  requests and aims a stacked one at the default branch, and opens and closes the pull request that joins several, on a branch
  `land/<number>`. When you say that a step is done, it ticks that off in the pull request's text. Everything else only reads
  GitHub, through your `gh`. Its notes are in `~/.local/state/software-factory/`.

These are checks in the program and rules that Claude follows, not a lock. What must never happen in a repo belongs in its
branch protection on GitHub.
