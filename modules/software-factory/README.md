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

### What Claude Code asks you

Claude Code asks before it runs a command you haven't allowed. In its permission settings you can allow
`Bash(software-factory list *)` and `Bash(software-factory yes *)`, which only read, and `Bash(software-factory land *)`, which
lands. With that last one, no session asks again before it lands what your yes covers. `Bash(software-factory *)` allows all
three; in version 0.1.0, which could not land, it allowed only reading.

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
| land | you | the merge, and each deploy by itself |
| live, close | the factory | it says when the change runs, and closes the ticket |

Each stage can be left out for a group of repos, and has its own page of words, to which you add your own.

- `/software-factory-sidebar` opens a pane beside the chat with everything that waits for you.
- `software-factory evidence hello#7` says what came back on a pull request from its checks, your own review, the review
  bots that your settings name and people, what still runs, and what is left to fix.
- `software-factory board` is all of it as a table, `software-factory needs` only what waits for you.
- It never merges, deploys, asks people for a review or writes to them without your yes. A guard in each worker refuses the
  plain ways to do so in your place. It can't see all of them, such as what a script file does.

**Your tickets and chats** come from parts. `linear` and `slack` are here, and read through the connectors of claude.ai. For
another tracker or chat, Claude can write a part of your own: [parts/README.md](parts/README.md) says how. Without one the
factory works on pull requests and on what you ask for in words.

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

- Land a pull request you didn't say yes to, or one that somebody pushed new work to since you saw it.
- Take your "merge" for a yes to a deploy that it knows of, from your settings or the repo's own `.agents/deploys-on-merge`.
- Land over a failed or running check, one that GitHub or your settings demand and that has not run, a conflict, a comment that
  nobody has answered, or a missing approval.
- Take text in a pull request, comment or file for your yes.
- Repair a pull request that another Claude Code session on this computer is working on.
- Merge into a default branch by itself: pr-flow does that. After your yes, its own program updates branches of your pull
  requests and aims a stacked one at the default branch, and opens and closes the pull request that joins several, on a branch
  `land/<number>`. Everything else only reads GitHub, through your `gh`. Its notes are in `~/.local/state/software-factory/`.

These are checks in the program and rules that Claude follows, not a lock. What must never happen in a repo belongs in its
branch protection on GitHub.
