"""The guard in the session of a worker of the factory. Whatever its brief says, a worker does not merge, open or
make a pull request that is no draft, ask people for a review, push to the default branch, write to a tracker, or start
and steer other sessions: all of it is for the main session, after the user's yes. scripts/workers.py puts the guard
into the worker's own settings, where it holds for its agents too; no other session runs it.

It sees each command of the tools that run a shell, each cloud task, and each call of a connector that a part of the
factory reads. Exit code 2 refuses the call, with the reason for the worker; a crash refuses it too ("onFailure":
"block"). Its one argument is {"<how the names of a connector's tools start>": ["<the rest of the name of each tool that
only reads>"]}.

It knows the plain ways to do these things, not every one. It can't see what a script or another file holds, what comes
into a shell through a pipe unless `echo` or `printf` wrote it, a deploy command, a connector that no part names, or a
message that reaches another session. There the text that the worker follows has to hold. It runs as a copy, with
whatever `python3` is there: so it needs no other file, and nothing newer than Python 3.8."""
import json
import os
import re
import sys

SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
INTO_A_SHELL = re.compile(r"\|[^|;&\n]*\b(%s)\b" % "|".join(SHELLS))
PROGRAMS = {"gh", "git", "claude", "pr-flow", "software-factory", "eval"} | SHELLS
# What can stand before the program that runs.
BEFORE = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "time", "command", "builtin", "exec", "env",
          "nohup", "timeout", "nice", "sudo", "xargs", "find", "devc", "npx"}
HEREDOC = re.compile(r"""<<(-?)[ \t]*(?:'([^'\n]+)'|"([^"\n]+)"|\\([\w.-]+)|([\w.-]+))""")
# Options with a value behind them.
VALUED = {"-R", "--repo", "-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header", "-q", "--jq", "-t",
          "--template", "-p", "--preview", "--input", "--cache", "--hostname"}
CLAUDE_READS = {"--version", "-v", "--help", "-h", "agents", "logs", "doctor", "mcp", "plugin", "plugins"}

MERGE = "A worker never merges. The main session lands a pull request, once the user has agreed."
READY = "A worker never takes a pull request out of draft. The main session does, once it has checked the work."
DRAFT = "A worker opens a pull request only as a draft: add `--draft`."
REVIEW = "A worker never asks people for a review. The main session does, once the user has agreed."
JUDGE = "A worker never closes a pull request and never writes a review of one. The main session does."
ISSUE = "A worker never writes to a tracker. The main session does. `gh issue list`, `view` and `status` work here."
PUSH = "A worker never pushes to the default branch, only to a branch of its own, and only with `git push`."
SESSION = ("A worker never starts, wakes or stops another Claude session: that one would run without the rules that "
           "hold here. An agent of your own is fine.")
SET = ("A worker never starts or ends a set or a pause, and never notes what the user picked. The main session does, "
       "in the user's own words.")
TOOL = "A worker only reads with this connector, and {} is not one of the tools that only read."
# What a call of GitHub's API is that writes to such a path, or that sends such a mutation.
PATHS = {r"/pulls/[^/]+/merge$|/merges$": MERGE, r"/requested_reviewers$": REVIEW, r"/pulls/[^/]+/reviews": JUDGE,
         r"/issues(/\d+)?$": ISSUE, r"/git/refs|/contents/": PUSH}
MUTATIONS = {r"\b(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest|mergeBranch)\b": MERGE,
             r"\bmarkPullRequestReadyForReview\b": READY, r"\brequestReviews\b": REVIEW,
             r"\b(closePullRequest|addPullRequestReview|submitPullRequestReview)\b": JUDGE,
             r"\b(createIssue|updateIssue|closeIssue)\b": ISSUE}
THEN = "Nothing ran. Don't do it another way: go on with the rest, and name this step in your last message."


class Level:
    """The line itself, or a `$(…)` or `(…)` in it: where it ends, and how far its present command is read."""
    def __init__(self, closer=""):
        self.closer, self.quoted, self.words, self.word = closer, False, [], None

    def add(self, text):
        self.word = (self.word or "") + text

    def end_word(self):
        self.words += [] if self.word is None else [self.word]
        self.word = None


def commands(line):
    """The commands that a shell runs for this line, each as its words. Text in quotes or in a heredoc is no command;
    what stands in `$(…)` is one, inside quotes too. `(` and `)` as the only word begin and end a shell of its own: a
    `cd` in there moves nothing outside."""
    found, levels, heredocs, i = [], [Level()], [], 0

    def end(level):
        level.end_word()
        if level.words:
            found.append(level.words)
        level.words = []

    while i < len(line):
        at, char, after = levels[-1], line[i], line[i + 1:i + 2]
        i += 1
        if char == "\\":
            i += 1
            if after != "\n":   # a line that goes on below
                at.add(after)
        elif char == at.closer and not at.quoted:
            end(levels.pop())
            found.append([")"])
        elif char == '"':
            at.quoted = not at.quoted
            at.add("")
        elif char == "`" or char + after == "$(":
            i += char == "$"
            at.add("$()")
            found.append(["("])
            levels.append(Level("`" if char == "`" else ")"))
        elif at.quoted:
            at.add(char)
        elif char == "'":
            stop = (line + "'").index("'", i)
            at.add(line[i:stop])
            i = stop + 1
        elif char == "(":
            end(at)
            found.append(["("])
            levels.append(Level(")"))
        elif char == "#" and at.word is None:
            i = (line + "\n").index("\n", i)
        elif char in ";&|\n)":
            end(at)
            if char == "\n" and heredocs:
                opening = commands(line[line.rfind("\n", 0, i - 1) + 1:i - 1])
                to_a_shell = SHELLS.intersection(os.path.basename(word) for words in opening for word in words)
                for tabs, word, plain in heredocs:
                    last = re.compile("^%s%s$" % ("\t*" if tabs else "", re.escape(word)), re.M).search(line, i)
                    if not last:   # then it was none, such as `1<<4`
                        continue
                    body, i = line[i:last.start()], last.end() + 1
                    if to_a_shell:
                        found += commands(body)
                    elif plain:   # the shell still runs the `$(…)` in it
                        found += commands('"%s"' % body.replace('"', ""))
                heredocs.clear()
        elif char in " \t":
            at.end_word()
        elif char + after == "<<" and HEREDOC.match(line, i - 1):
            m = HEREDOC.match(line, i - 1)
            heredocs.append((m[1], m[m.lastindex], m.lastindex == 5))
            i = m.end()
        else:
            at.add(char)
    for level in reversed(levels):
        end(level)
    return found


def calls(line):
    """(program, its arguments) for each command that this line runs: `timeout 60 gh pr merge` is a call of `gh`."""
    for words in commands(line):
        if os.path.basename(words[0]) in BEFORE or re.match(r"\w+=", words[0]):
            words = words[next((n for n, w in enumerate(words) if os.path.basename(w) in PROGRAMS), len(words)):]
        name, args = os.path.basename((words or [""])[0]), words[1:]
        if name in SHELLS:
            script = next((n for n, w in enumerate(args) if re.match(r"-\w*c", w)), len(args)) + 1
            yield from (("(", []), *calls("".join(args[script:script + 1])), (")", []))
        elif name in ("echo", "printf") and INTO_A_SHELL.search(line):
            yield from (("(", []), *calls("\n".join([" ".join(args), *args])), (")", []))
        elif name == "eval":
            yield from calls(" ".join(args))
        else:
            yield name, args


def helps(args):
    """Whether this is `--help` right behind the plain names of a command, with a redirection next, such as `2>&1`. After
    anything else than names it may ask for no help: in `--body --help` it is a text, and in `> --help 2>&1` a file."""
    first = next((n for n, w in enumerate(args) if not re.fullmatch(r"\w[\w./:-]*", w)), len(args))
    return args[first:first + 1] == ["--help"] and bool(re.match(r"\d*>", "".join(args[first + 1:first + 2])))


def refused(line, start):
    """Why this shell command may not run in a worker's session, or "". `start`: the folder it runs in."""
    if re.search(r"/write-key\b", line):   # the token with which the main session writes to a tracker
        return ISSUE
    folder, outside = start, []
    for name, args in calls(line):
        plain = [w for w, before in zip(args, ["", *args]) if w[:1] != "-" and before not in VALUED]
        if name == "(":
            outside.append(folder)
        elif name == ")":
            folder = outside.pop()
        elif args[-1:] in (["--help"], ["-h"]) or helps(args):
            continue
        elif name == "cd":
            folder = os.path.join(folder, os.path.expanduser((args or ["~"])[0]))
        elif name == "gh" and (why := by_gh(plain, args, line)):
            return why
        elif name == "pr-flow" and "open" in plain and "--draft" not in args:
            return DRAFT
        elif name == "pr-flow" and "watch" in plain and any(w.startswith("--merge") for w in args):
            return MERGE
        elif name == "software-factory" and plain[:1] in (["land"], ["yes"], ["alone"]):
            return MERGE
        elif name == "software-factory" and (plain[:1] in (["set"], ["pause"]) or plain[:2] == ["items", "picked"]):
            return SET
        elif name == "software-factory" and {"start", "tell", "rm"}.intersection([w for w in plain if w != "workers"][:1]):
            return SESSION
        elif name == "claude" and not CLAUDE_READS.intersection(args[:1]):
            return SESSION
        elif name == "git" and to_default(args, folder, start):
            return PUSH
    return ""


def by_gh(plain, args, line):
    """The same for a call of `gh`. `plain`: its arguments without the options and their values."""
    what, verb = (*plain, "", "")[:2]
    if what == "api":
        if re.search(r"/pulls/\d+$", verb) and any(w.endswith("state=closed") for w in args):
            return JUDGE
        known = MUTATIONS if verb == "graphql" else PATHS if writes(args) else {}
        return next((why for form, why in known.items() if re.search(form, line if verb == "graphql" else verb)), "")
    if what == "issue":
        return "" if verb in ("", "list", "view", "status") else ISSUE
    if what != "pr":
        return ""
    if verb in ("create", "new", "edit") and any(re.match(r"--(add-)?reviewer|-r", w) for w in args):
        return REVIEW
    if verb in ("create", "new") and not any(re.match(r"--draft$|-[a-zA-Z]*d", w) for w in args):
        return DRAFT
    return {"merge": MERGE, "ready": READY, "close": JUDGE, "review": JUDGE}.get(verb, "")


def writes(args):
    """Whether this `gh api` call is no GET: gh sends a POST as soon as there is a field, unless a method is named."""
    named = re.search(r"(?:^|\0)(?:-X|--method)[=\0]?(\w+)", "\0".join(args))
    return named[1].upper() != "GET" if named else any(re.match(r"-[fF]|--(raw-)?field|--input", w) for w in args)


def to_default(args, folder, start):
    """Whether this git command pushes to the default branch. `start` counts too, where `folder` is no folder, because a
    variable names it: a worker starts in the clone of its repo."""
    while args and args[0].startswith("-"):
        if args[0] == "-C":
            folder = os.path.join(folder, *args[1:2])
        args = args[2:] if args[0] in ("-C", "-c") else args[1:]
    if args[:1] != ["push"]:
        return False
    import subprocess   # only here: every other command is spared the wait for it

    def git(*asks):
        return subprocess.run(["git", "-C", folder, *asks], capture_output=True, text=True, timeout=10).stdout.strip()

    here = git("rev-parse", "--abbrev-ref", "HEAD")
    if not here:
        folder = start
    default = {"main", "master", git("symbolic-ref", "--short", "refs/remotes/origin/HEAD").partition("/")[2] or "main"}
    named = [w for w, before in zip(args[1:], args) if w[:1] != "-" and before not in ("-o", "--push-option")]
    targets = [re.sub(r"^\+?(.*:)?(refs/heads/)?", "", w) for w in named[1:]] or [here]
    targets = [here if target in ("HEAD", "@") else target for target in targets]
    return bool({"--all", "--mirror"}.intersection(args) or default.intersection(targets))


def main():
    event = json.load(sys.stdin)
    tool, why = event["tool_name"], ""
    if tool in ("Bash", "Monitor", "PowerShell"):
        why = refused(event["tool_input"].get("command", ""), event["cwd"])
    elif tool == "RemoteTrigger":
        why = SESSION
    for start, reads in json.loads(sys.argv[1]).items():
        if tool.startswith(start) and tool[len(start):] not in reads:
            why = TOOL.format(tool[len(start):])
    if why:
        print(why, "Nothing ran." if why == DRAFT else THEN, file=sys.stderr)
        sys.exit(2)


main()
