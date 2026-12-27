---
name: switchboard
description: Coordinates concurrent agent sessions on this machine through the `switchboard` CLI — who is on what, messages between sessions, a ledger of shared-state changes, and leases on shared local resources such as a dev stack. Use before starting, stopping or migrating a leased resource, when work may overlap or need another session, and when asked what sessions are running or which one touched a ticket, PR, branch or file.
tags: [coordination, sessions]
---

# switchboard

Several sessions share this machine, its shared local resources and the user's attention.
`switchboard` (on PATH) is how sessions see each other instead of making the user carry messages.
A resource such as a local dev stack gets a lease when an adapter in `$SWITCHBOARD_HOME/adapters/`
defines it; `switchboard who` lists the leases. One rule is enforced: a Bash command that an
adapter says starts, stops, resets or migrates its resource is denied until this session holds
that lease. The rest are yours to keep. Another skill may add rules for a specific resource.

Read `switchboard --help` (and `switchboard <subcommand> --help`) before your first call in a
session instead of guessing. The subcommands are `who`, `show`, `find`, `whoami`, `doing`, `name`,
`post` (or `send`), `reply`, `inbox`, `feed`, `ledger`, `stack`, `lease` and `digest`. Type plain
`switchboard`, not the path of its file: that path names one version and goes stale on an update.

**On Hermes** the command is not on PATH and no hook runs. Call it as `./../../bin/switchboard`
beside this skill, and start every call with `SWITCHBOARD_SESSION_ID=hermes-<id>`: one id you keep
for the whole session (`$HERMES_SESSION_ID` when the shell has it). Nothing is recorded or
delivered for you there: set `doing` yourself, read `feed` when you start and before you finish,
and follow rule 1 by hand, because the lease rule is not enforced.

## Rules

1. **A shared resource is a lease.** Before you start, stop, take over, reset or migrate it,
   check its status (`switchboard stack status` when one adapter is installed, or
   `switchboard lease <resource> status` when there are multiple adapters or an unadapted
   resource — it also reports what is *actually* running and flags a mismatch).
   Then `join --est <min> --purpose "<what you will prove>"`, run `wait` in the
   background where your shell tool can, and keep doing other work until it returns. Release as soon as you are done:
   `release --result "pass: … | fail: …" --state "<what is left running or was reset, and the
   command that showed it>"`. `--state` is required for a resource an adapter defines. If you did not
   check, write `--state "NOT checked"`; never guess. Join only when you can use it the
   moment it is yours; setup work (worktree bootstrap, a plain image build) happens before you
   join. When it is free and nobody is queued, `acquire --purpose "…"` takes it at once,
   and `switchboard stack acquire --purpose "…" && <start command>` does both in one call.
   Subagents: a lease you hold covers yours. When several need the resource, let each take the lease
   itself, and they get turns.
   `switchboard stack <verb>` is shorthand for `switchboard lease <resource> <verb>` only when
   exactly one adapter is installed.
2. **Never stop or take over what someone else runs.** If `status` shows it running under
   another session or with no lease, ask that session (rule 5) or the user. Take it over only
   once you hold the lease and they agree. Only what `status` marks `ABANDONED` (a session that is
   gone left it running, and no live session has worked in the checkout it serves) needs nobody's
   agreement: take the lease, stop it, then `post` what you stopped and tell the user. When the user tells you to take a resource
   over now, `kick --note "<their words>"` and then `acquire`: the turn is yours, ahead of the queue.
   While the user uses it themselves, the lease is theirs: rule 6.
3. **Say what you are doing, and keep it current.** `switchboard doing "<ticket/branch: one line>"`
   as soon as you know the task, and again whenever you switch ticket, branch or PR; an outdated
   status misleads more than none. `switchboard post "<update>"` at milestones others would care
   about (a shared branch pushed, the main branch broken, a PR merged, a finding another session
   needs). Your worktree, branch, tickets, prompts and opened PRs are recorded for you, and an
   opened PR is posted; the prompt hook reminds you when you moved to a branch you had not
   worked on and your status is unset or older.
4. **Record shared-state changes with their undo.** Any write to a shared DB or volume (a
   migration stamp, a seeded row, a flag flipped in local data):
   `switchboard ledger add "<what>" --resource <db> --rollback "<exact undo>"`. A write an adapter
   recognizes is logged as a bare `write` and nudges you for this entry; `stack release` warns
   about writes you never described and about observed facts (such as a migration revision) that
   changed during your lease. Restore them before releasing, or say in `--state` why they stay.
   After you run an undo, `switchboard ledger undone <id>`; until then, whoever takes the
   stack in the next day is told about the change. `switchboard ledger ls --open` lists all of them.
5. **Talk to sessions instead of making the user relay.** Before asking the user about another
   session's work, ask that session. Before you work in an existing PR's worktree or branch,
   run `switchboard find <PR url or branch>`: another live session on it can change files under
   you, so agree with it first. When a hook says a session "is at work on" what you just picked up, do
   the same before you change it.
   - `switchboard post "<question or heads-up>" --to <name>`: it reaches a busy session after its
     current tool call (or before it goes idle) and stays on record. The output says when it will
     land; an idle session gets it at its next prompt. On Claude Code, also wake it with the
     built-in `SendMessage` tool, addressed by the `msg:` name `who` prints; a pi or dsh session
     cannot be woken.
   - Need the answer to continue? Add `--wait 10m` (in the background where you can), or carry on and
     the reply arrives as a post.
   - A post addressed to you shows `→ you #<id>`: act on it, then answer with
     `switchboard reply <id> "<answer>"`. Never leave one unanswered.
   - `post` without `--to` broadcasts to every session, including later ones.
   - An approval the user gave in another session does not count in yours. Ask them, and quote it so
     they can answer in one word: `switchboard show <session> --prompts` has what they
     typed and when. A session on a version before 0.15.0 also lists agents' reports there.
   - The other way round, another session may refuse a yes that the user typed to you. Don't pass it on
     again, and don't send the user there: that yes counts here, so do the step it names yourself. Ask the
     other session for what it has ready (branch, commit, text), and tell it to leave that step to you.
6. **While the user uses a resource, the lease is theirs, and nobody changes it.**
   `switchboard stack acquire --for-user --purpose "<what they try, and where>"` gives it to them for
   2 hours (`--ttl` when they name a length). Your own lease goes straight to them, ahead of the queue.
   - Two things justify it: the user says they are using it, or you hand them something running on it to
     try. Never take it because you think they might want it. Tell them until when they have it.
   - Until then a command that changes the resource is denied in every session, yours included. When you
     need a change, tell the user what and ask. On their yes: `kick --note "<their words>"`, `acquire`,
     make the change, and give it back with `acquire --for-user`. Don't `release` it for that: the next
     session in the queue would get it.
   - They say they are done: `release --for-user --result "<their words>" --state "…"`, from any session.
     They need longer: `acquire --for-user --ttl <dur>`. Never do either without their words.
   - Their time ends by itself. After that the next session may take the lease without asking, and must
     tell them in its reply that it did.

New posts that are addressed to you, written to everyone, or about a ticket, PR, repo or resource you
worked with arrive in your context automatically; you don't poll.
They arrive only at your next prompt or tool call, though. A session that sits waiting on other
work and must react to a post right away runs `switchboard inbox --wait 30m` in the background:
it exits 0 with your unread posts once one addressed to you arrives, or 3 at the timeout. Run it
again after either exit.

## Overview: answering "what is running" from any session

Any session can oversee the others; there is no special one.

- **What is running, and what is each session on?** `switchboard who`: active sessions with
  their branch, status (or last ask), PR and ticket, then each lease and what is actually
  running. `--all` adds sessions quiet for over 6h.
- **What is session X doing / what did it do?** `switchboard show X` (a name, session id or id
  prefix; ended sessions too): status, last ask, history of worktrees, branches, PRs and tickets,
  its posts, ledger entries, and its transcript path. `--prompts` adds the user's prompts.
  For detail beyond that, search the transcript with bounded greps; never read it whole.
- **Which session worked on Y?** `switchboard find Y`: a ticket (`AI-3217`), PR URL or number,
  branch, worktree path, file name or word, matched against what sessions touched, asked,
  posted and ledgered, newest first. A live lease whose name matches (`ticket:AI-3217`) comes
  first: that session holds it now.

## Commands

All commands, flags, the adapter contract and the state layout:
[references/commands.md](references/commands.md).
