"""The guard in the session of a build worker of the factory. Whatever its brief says, a worker does not merge, take a
pull request out of draft, push to the default branch, write to a tracker, or start and steer other sessions: all of it
is for the main session, after the user's yes. scripts/workers.py puts the guard into the worker's own settings, where
it holds for its agents too; no other session runs it.

It sees each shell command, and each call of a connector that a part of the factory reads. Exit code 2 refuses the call,
with the reason for the worker; a crash refuses it too ("onFailure": "block"). Its one argument is
{"<how the names of a connector's tools start>": ["<the rest of the name of each tool that only reads>"]}.

It can't see what a script file does, a deploy command, a connector that no part names, or an issue written with
`gh api`. There the text that the worker follows has to hold. It runs as a copy, with whatever `python3` is there: so it
needs no other file, and nothing newer than Python 3.8."""
import json
import os
import re
import sys

SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
PROGRAMS = {"gh", "git", "claude", "pr-flow", "software-factory", "eval"} | SHELLS
# What can stand before the program that runs.
BEFORE = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "time", "command", "builtin", "exec", "env",
          "nohup", "timeout", "nice", "sudo", "xargs", "find"}
HEREDOC = re.compile(r"""<<(-?)[ \t]*(?:'([^'\n]+)'|"([^"\n]+)"|\\([\w.-]+)|([\w.-]+))""")
TO_A_SHELL = re.compile(r"(?:^|[\s;|&(/])(?:ba|z|da|k)?sh(?=\s|$)")
MERGE_PATH = re.compile(r"pulls/[^/]+/merge$|/merges$")
MUTATION = re.compile(r"\b(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest|mergeBranch"
                      r"|markPullRequestReadyForReview)\b")
CLAUDE_READS = {"--version", "-v", "--help", "-h", "agents", "logs", "doctor", "mcp", "plugin", "plugins"}

MERGE = "A worker never merges. The main session lands a pull request, once the user has agreed."
READY = "A worker never takes a pull request out of draft. The main session does, once it has checked the work."
ISSUE = "A worker never writes to a tracker. The main session does. `gh issue list`, `view` and `status` work here."
PUSH = "A worker never pushes to the default branch, only to a branch of its own."
SESSION = ("A worker never starts, wakes or stops another Claude session: that one would run without the rules that "
           "hold here. An agent of your own is fine.")
TOOL = "A worker only reads with this connector, and {} is not one of the tools that only read."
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
    what stands in `$(…)` is one, inside quotes too."""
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
        elif char == '"':
            at.quoted = not at.quoted
            at.add("")
        elif char == "`" or char + after == "$(":
            i += char == "$"
            at.add("$()")
            levels.append(Level("`" if char == "`" else ")"))
        elif at.quoted:
            at.add(char)
        elif char == "'":
            stop = (line + "'").index("'", i)
            at.add(line[i:stop])
            i = stop + 1
        elif char == "(":
            end(at)
            levels.append(Level(")"))
        elif char == "#" and at.word is None:
            i = (line + "\n").index("\n", i)
        elif char in ";&|\n)":
            end(at)
            if char == "\n" and heredocs:
                opening = line[line.rfind("\n", 0, i - 1) + 1:i - 1]
                for tabs, word, plain in heredocs:
                    last = re.compile("^%s%s$" % ("\t*" if tabs else "", re.escape(word)), re.M).search(line, i)
                    if not last:   # then it was none, such as `1<<4`
                        continue
                    body, i = line[i:last.start()], last.end() + 1
                    if TO_A_SHELL.search(opening):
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
            yield from calls("".join(args[script:script + 1]))
        elif name == "eval":
            yield from calls(" ".join(args))
        else:
            yield name, args


def refused(line, folder):
    """Why this shell command may not run in a worker's session, or ""."""
    for name, args in calls(line):
        plain = [w for w, before in zip(args, ["", *args]) if w[:1] != "-" and before not in ("-R", "--repo")]
        if name == "cd":
            folder = os.path.join(folder, os.path.expanduser((args or ["~"])[0]))
        elif name == "gh" and plain[:1] == ["api"]:
            mutation = MUTATION.search(line) if "graphql" in plain else None
            if mutation or any(map(MERGE_PATH.search, args)):
                return READY if mutation and mutation[1].startswith("mark") else MERGE
        elif name == "gh" and plain[:2] == ["pr", "merge"]:
            return MERGE
        elif name == "gh" and plain[:2] == ["pr", "ready"]:
            return READY
        elif name == "gh" and plain[:1] == ["issue"] and plain[1:2] not in ([], ["list"], ["view"], ["status"]):
            return ISSUE
        elif name == "pr-flow" and "watch" in plain and any(w.startswith("--merge") for w in args):
            return MERGE
        elif name == "software-factory" and plain[:1] in (["land"], ["yes"]):
            return MERGE
        elif name == "software-factory" and (plain[:1] in (["start"], ["tell"]) or plain[:2] == ["workers", "rm"]):
            return SESSION
        elif name == "claude" and not CLAUDE_READS.intersection(args[:1]):
            return SESSION
        elif name == "git" and to_default(args, folder):
            return PUSH
    return ""


def to_default(args, folder):
    """Whether this git command pushes to the default branch."""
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
    default = {"main", "master", git("symbolic-ref", "--short", "refs/remotes/origin/HEAD").partition("/")[2] or "main"}
    named = [w for w, before in zip(args[1:], args) if w[:1] != "-" and before not in ("-o", "--push-option")]
    targets = [re.sub(r"^\+?(.*:)?(refs/heads/)?", "", w) for w in named[1:]] or [here]
    targets = [here if target in ("HEAD", "@") else target for target in targets]
    return bool({"--all", "--mirror"}.intersection(args) or default.intersection(targets))


def main():
    event = json.load(sys.stdin)
    tool, why = event["tool_name"], ""
    if tool == "Bash":
        why = refused(event["tool_input"].get("command", ""), event["cwd"])
    for start, reads in json.loads(sys.argv[1]).items():
        if tool.startswith(start) and tool[len(start):] not in reads:
            why = TOOL.format(tool[len(start):])
    if why:
        print(why, THEN, file=sys.stderr)
        sys.exit(2)


main()
