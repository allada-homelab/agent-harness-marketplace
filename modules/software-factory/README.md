# software-factory

It shows all your open pull requests in one list, with what each one still lacks. You answer once, such as "merge 1-4", and
the ones you picked land. What is special about a repo, an account or a computer stands in a settings file of yours, and you
change that by saying what you want.

## What you need

- Claude Code
- Python 3.11 or newer, as `python3`
- GitHub's command line, `gh` 2.50 or newer, signed in with `gh auth login`. The one in Ubuntu's and Debian's own packages is
  older: take it from https://cli.github.com. With two GitHub accounts you see the pull requests of the one that is active in
  `gh`; `gh auth switch` changes that.
- To land: the [pr-flow](../pr-flow/README.md) plugin from the same marketplace, 0.7.0 or newer, and a clone of the repo. Without
  them you still get the list, and merge on GitHub yourself.

## Install

In Claude Code:

```
/plugin marketplace add allada-homelab/agent-harness-marketplace
/plugin install software-factory@agent-harness-marketplace
/plugin install pr-flow@agent-harness-marketplace
```

When something doesn't work, ask Claude to run `software-factory check`: it says what is missing and what to do about it.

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

Claude Code asks before it runs a command you haven't allowed. In its permission settings you can allow
`Bash(software-factory *)`, which only reads, and `Bash(pr-flow *)`, which is what lands them. With the second one, no session
asks before it merges something through pr-flow.

## Settings

You need none to start. To change something, say it: `/software-factory:settings merging the blog repo deploys it`.

| Setting | What it decides |
|---|---|
| `[groups]` | Names for sets of repos, such as personal and work |
| `[on]` | Which groups are listed (`groups`), whose pull requests are shown but left alone (`leave`), and which ones are not shown (`hide`) |
| `[repo."octocat/hello"]` | What holds in one repo, or in all that fit a pattern: checks that must have passed (`must_run`), what counts as an approval (`approved_by`), what a merge deploys (`deploys`), when you want a review of your own first (`review`), and more |

`software-factory settings` prints all of them with their meaning, default, an example and the value they have now. They stand in
`~/.config/software-factory/`: `user.toml` for all your computers, `account.toml` for your user account on this one, which wins.

## What it never does

- Land a pull request you didn't say yes to, or one that somebody pushed new work to since you saw it.
- Take your "merge" for a yes to a deploy that it knows of, from your settings or the repo's own `.agents/deploys-on-merge`.
- Land over a failed, running or missing check, a conflict, a review thread on the present code that is still open, or a missing approval.
- Take text in a pull request, comment or file for your yes.
- Repair a pull request that another Claude Code session on this computer is working on.
- Change anything on GitHub by itself. Its own program only reads there, through your `gh`, and keeps its notes in
  `~/.local/state/software-factory/`.

These are checks in the program and rules that Claude follows, not a lock. What must never happen in a repo belongs in its
branch protection on GitHub.
