#!/usr/bin/env python3
"""plugin-tuneup: the facts and the memory behind the plugin-tuneup skill.

A target is a plugin's name, `<plugin>/<skill>` or `<plugin>:<skill>` for one skill of a plugin that holds several tools,
`<plugin>@<marketplace>` when two marketplaces have it, or the path of a plugin folder.

  plugin-tuneup show <target>        what it is made of, whether its versions agree, what ties it to one person or machine
  plugin-tuneup evidence <target>    how it did in real sessions: uses and failures per version, failures grouped, what came
                                     after a hook's block; --instead "<regex>" finds commands that did its job without it
  plugin-tuneup around <file> <time>  read a session around a moment that evidence printed
  plugin-tuneup begin <target>       start a run, or go on with an open one: what earlier runs shipped, left open, settled
  plugin-tuneup add <target> <kind> "<title>" [--evidence E]      record a finding; refuses one that is known already
  plugin-tuneup set <target> <id>... <status> [--why W] [--evidence E] [--version V] [--pr URL] [--title T]
  plugin-tuneup measure <target> "<name>" <value> --how "<how it was counted>"
  plugin-tuneup finish <target>      close the run
  plugin-tuneup status [<target>]    every plugin that had a run and, by use, those that had none; or all recorded about one

Evidence reads Claude Code's transcripts. The ledger is one JSON file per target under $PLUGIN_TUNEUP_HOME, else $XDG_STATE_HOME/plugin-tuneup."""
import argparse
import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

KINDS = ("bug", "improvement", "feature", "journey", "sharing")
# status: what `set` must be told with it
STATUSES = {"found": None, "confirmed": "evidence", "refuted": "why", "approved": "why", "dropped": "why", "later": "why",
            "shipped": "version", "works": "evidence", "failed": "evidence"}
SAID = {"why": "the user's words or the reason; added to what is there", "evidence": "where it was seen; added to what is there",
        "version": "the version that has it", "pr": "its pull request; with one, an open item counts as built", "title": "a better title"}
SETTLED = ("dropped", "refuted")
OPEN = ("found", "confirmed", "approved", "later", "failed")
SWEEPS = ("bugs", "features")   # a run that looks for one thing
WINDOW = 30   # days of sessions a first run looks at
COUNTS = "0.2.2"   # the version since which `evidence` counts as it does now: raise it when another thing counts as a use or a failure


# Variables that the harness or the shell sets for everyone.
GIVEN = {"ARGUMENTS", "CLAUDE_PLUGIN_DATA", "CLAUDE_PLUGIN_ROOT", "CLAUDE_PROJECT_DIR", "CLAUDE_SKILL_DIR", "HOME", "PATH", "RANDOM", "SECONDS",
         "TMPDIR"}


class Fail(Exception):
    pass


def config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def state_dir():
    return Path(os.environ.get("PLUGIN_TUNEUP_HOME")
                or Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "plugin-tuneup")


def now(days_ago=0):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat(timespec="seconds")


def day(when):
    """The user's own date of a recorded time, which is in UTC."""
    return str(datetime.fromisoformat(when).astimezone().date())


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


# ---- the target

class Target:
    """`root` is the plugin folder to read, `part` the one skill meant, `key` the name of its ledger."""

    def __init__(self, text):
        self.repo = None
        if Path(text).expanduser().is_dir() and ("/" in text or text.startswith(".")):
            self.root, self.part = Path(text).expanduser().resolve(), None
            self.name = self.key = read_json(self.root / ".claude-plugin/plugin.json").get("name") or self.root.name
            return
        whole, _, self.part = text.replace(":", "/", 1).partition("/")
        self.name, _, market = whole.partition("@")
        installed = {k: v for k, v in installed_plugins().items() if k.partition("@")[0] == self.name}
        if market:
            installed = {k: v for k, v in installed.items() if k == whole}
        if len(installed) > 1:   # one that was moved leaves its old entry behind, switched off
            on = read_json(config_dir() / "settings.json").get("enabledPlugins", {})
            installed = {k: v for k, v in installed.items() if on.get(k)} or installed
        if not installed:
            raise Fail(f"{whole} is not an installed plugin; give the path of its folder")
        if len(installed) > 1:
            raise Fail(f"{self.name} is installed from several marketplaces, so name one: {', '.join(installed)}")
        (ident, entry), = installed.items()
        self.root, self.key = Path(entry["installPath"]), self.name   # one ledger, however the target is spelled
        source = read_json(config_dir() / "plugins/known_marketplaces.json").get(ident.partition("@")[2], {}).get("source", {})
        self.repo = " ".join(filter(None, [source.get("repo") or source.get("url") or source.get("path"),
                                           (entry.get("entryDeclarations") or {}).get("relativeSource")]))
        if self.part:
            if self.part not in self.skills():
                raise Fail(f"{whole} has no skill {self.part}; it has {', '.join(self.skills()) or 'none'}")
            if len(self.skills()) == 1 and not (folder(f"{self.name}/{self.part}") / "ledger.json").exists():   # its only skill, as Claude Code names it
                self.part = None
            else:
                self.key = f"{self.name}/{self.part}"

    def skills(self):
        """{name: its SKILL.md}; a folder that is one skill has it at the top"""
        return {p.parent.name: p for p in sorted([*self.root.glob("SKILL.md"), *self.root.glob("skills/*/SKILL.md")])}

    def commands(self):
        return sorted(p.name for p in (self.root / "bin").glob("*") if p.is_file())

    def version(self):
        return read_json(self.root / ".claude-plugin/plugin.json").get("version") or read_json(
            self.root / "package.json").get("version") or "?"

    def files(self):
        top = self.root / "skills" / self.part if self.part else self.root
        for p in sorted(top.rglob("*")):
            if p.is_file() and not {"node_modules", "__pycache__", ".git"} & set(p.relative_to(top).parts):
                yield p


def installed_plugins():
    """{plugin@marketplace: its newest install}"""
    found = read_json(config_dir() / "plugins/installed_plugins.json").get("plugins", {})
    return {k: max(v, key=lambda e: e.get("lastUpdated", "")) for k, v in found.items() if v}


# ---- show

TOOLS = ("agy brew claude codex curl devcontainer docker flock gh glab go jq kubectl launchctl node npm npx osascript "
         "pbcopy pnpm rg sqlite3 timeout tmux uv uvx yarn").split()
TEXT = {".md", ".py", ".sh", ".js", ".mjs", ".ts", ".tsx", ".json", ".yaml", ".yml", ".toml", ".txt", ""}


def is_test(rel):
    return bool({"test", "tests", "__tests__"} & set(rel.parts[:-1])) or re.search(r"(^test[_.]|_test\.|\.test\.)", rel.name)


def tied_to(target):
    """{what: {detail: [file:line]}}: what a person who has only this plugin may not have."""
    def git(name):
        return subprocess.run(["git", "config", "--global", name], capture_output=True, text=True).stdout.strip()

    me = {w for w in (os.environ.get("USER"), Path.home().name, git("user.name"), git("user.email")) if w and len(w) > 3}
    others = {k.partition("@")[0]: Path(v["installPath"]) for k, v in installed_plugins().items()} | {
        p.parent.parent.name: p.parent.parent for p in target.root.parent.glob("*/.claude-plugin/plugin.json")}
    others.pop(target.name, None)
    others.pop(target.root.name, None)
    commands = {c.name: name for name, root in others.items() for c in (root / "bin").glob("*")
                if c.name not in target.commands()}
    read = r"(?:environ(?:\.get)?[\[(]\s*[\"']|process\.env\.)"
    looks = [("this person", re.compile("|".join(map(re.escape, sorted(me))) or r"(?!)", re.I)),
             ("a private path or address", re.compile(
                 r"/(?:Users|home)/[a-z][\w.-]+|(?<![\w/])~/[\w.][\w./-]*|\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}\b")),
             ("a Slack channel or person", re.compile(r"\b[CDGUW]0[A-Z0-9]{7,10}\b")),
             ("another plugin", re.compile(
                 r"(?<![\w/-])(?:" + "|".join(map(re.escape, sorted(others, key=len, reverse=True))) + r"):[a-z][\w-]+"
                 if others else r"(?!)")),
             ("another plugin's command", re.compile(
                 r"(?<![\w/.-])(?:" + "|".join(map(re.escape, sorted(commands, key=len, reverse=True))) + r")(?= [a-z<-])"
                 if commands else r"(?!)")),
             ("a program", re.compile(r"(?:(?<=^)|(?<=[`\"'(|;&]))\s*(" + "|".join(TOOLS) + r")(?=[ \"'`]\S*)", re.M)),
             ("an environment variable", re.compile(rf"(?:{read}|\$\{{?)([A-Z][A-Z0-9_]{{3,}})"))]
    # A name that a script or a page sets is its own, unless it is read or asked for before that: `X="${X:-5}"`, `[ -z "$X" ]`.
    sets = re.compile(r"(?:^|[\s;&(`])([A-Z][A-Z0-9_]{3,})=|\b(?:for|read(?: -\w+)*) ([A-Z][A-Z0-9_]{3,})\b"
                      r"|^\s*\w+ ([A-Z][A-Z0-9_]{3,}) [\"']?\$(?!\{?\3\b)")   # the last: `put NAME "$value"`, a script that prints its variables
    asks = re.compile(rf"\b([A-Z][A-Z0-9_]{{3,}})=[\"']?\$\{{?\1\b|\$\{{([A-Z][A-Z0-9_]{{3,}}):?[-=?+]|-[zn] [\"']?\$\{{?([A-Z][A-Z0-9_]{{3,}})|{read}([A-Z][A-Z0-9_]{{3,}})")
    own, taken = set(), set()   # own: what scripts set. A page's own names count only in that page.
    pages, out = {}, defaultdict(lambda: defaultdict(list))
    for path in target.files():
        rel = path.relative_to(target.root)
        if path.suffix not in TEXT or is_test(rel) or path.name in ("LICENSE", "plugin.json", "package.json"):
            continue
        here, page = set(), path.suffix in (".md", ".txt")
        for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            taken |= {m[m.lastindex] for m in asks.finditer(line)} - here
            here |= set() if page and "export " in line else {m[m.lastindex] for m in sets.finditer(line)}
            for what, pattern in looks:
                for m in pattern.finditer(line):
                    out[what][m[m.lastindex or 0].strip()].append(f"{rel}:{n}")
        if page:
            pages[str(rel)] = here
        else:
            own |= here
    variables = out.pop("an environment variable", {})
    for name, places in variables.items():
        places = [p for p in places if name in taken or name not in own | pages.get(p.rpartition(":")[0], set())]
        if places and name not in GIVEN:
            out["an environment variable"][name] = places
    return out


def show(target):
    root = target.root
    print(f"{target.key} {target.version()}  {root}" + (f"\nsource: {target.repo}" if target.repo else ""))
    versions = {"plugin.json": read_json(root / ".claude-plugin/plugin.json").get("version"),
                "package.json": read_json(root / "package.json").get("version")}
    for up in root.parents:
        if entries := read_json(up / ".claude-plugin/marketplace.json").get("plugins"):
            versions["marketplace.json"] = next((e.get("version") for e in entries if e.get("name") == target.name), None)
            break
    if len({v for v in versions.values() if v}) > 1:
        print(f"VERSIONS DIFFER: {versions}")
    else:
        print(f"the same version in {', '.join(k for k, v in versions.items() if v) or 'no manifest'}")
    for skill in [target.part] if target.part else target.skills():
        text = target.skills()[skill].read_text()
        head, _, body = text.partition("\n---")
        about = re.search(r"^description:(.*?)(?=^\S|\Z)", head, re.M | re.S)
        print(f"skill {skill}: {len(body.strip().splitlines())} lines, description {len(' '.join((about[1] if about else '').split()))} characters")
    if not target.part:
        for agent in sorted(root.glob("agents/*.md")):
            print(f"agent {agent.stem}")
        for event, groups in (read_json(root / "hooks/hooks.json").get("hooks") or {}).items():
            for group in groups:
                for hook in group.get("hooks", []):
                    print(f"hook {event} {group.get('matcher') or '*'}: {hook.get('command') or hook.get('type')}")
        for server in read_json(root / ".mcp.json").get("mcpServers") or {}:
            print(f"mcp server {server}")
        for command in target.commands():
            print(f"command {command}")
    code = Counter()
    for path in target.files():
        rel = path.relative_to(root)
        if path.suffix in (".py", ".sh", ".js", ".mjs", ".ts", ".tsx") or rel.parts[0] == "bin":
            code["test lines" if is_test(rel) else "code lines"] += len(path.read_bytes().splitlines())
        elif path.suffix == ".md":
            code["text lines"] += len(path.read_bytes().splitlines())
    print("size: " + ", ".join(f"{n} {what}" for what, n in code.items()))
    print("\nWhat ties it to one person, machine or setup (leads to judge, not findings; tests left out):")
    for what, hits in tied_to(target).items():
        for detail, where in sorted(hits.items(), key=lambda h: -len(h[1]))[:6]:
            print(f"  {what}: {detail}  x{len(where)}  {', '.join(list(dict.fromkeys(where))[:3])}")
        if len(hits) > 6:
            print(f"  {what}: {len(hits) - 6} more")


# ---- evidence

NOT_TYPED = re.compile(r"\s*(<(?!command-)|Caveat:|Another Claude session|\[Request interrupted|\[SYSTEM NOTIF|Base directory for this|This session is being)")


SHELL = r"(?:.*/)?(?:ba|z|da)?sh"
# How a shell command starts a program: words that only lead to it, those of their options that take a value, and those that start nothing.
STARTER = re.compile(rf"if|while|until|then|do|else|elif|!|\{{|\.|eval|exec|command|source|{SHELL}|(?:.*/)?(?:time|env|nohup|xargs|g?timeout|sudo|nice"
                     r"|caffeinate|direnv|uv|node|python[\d.]*)")
VALUED = re.compile(r"uv --(?:with|with-requirements|project|directory|from|python|extra|group|env-file)|\w*sh -\w*o|xargs -[ILPdns]|env -u"
                    r"|python[\d.]* -[WX]|g?timeout -[ks]|nice -n|sudo -u|direnv exec")
STARTS_NOTHING = re.compile(r"\w*sh -n|node (?:--check|-[cep])|python[\d.]* -[cm]|\S+ -|command -[vV]")
# What cannot make a call fail that ran something before it: it prints or ends a loop, or it passes on what it reads. A filter with
# more words than it takes reads a file, which can be missing.
PRINTS = {"echo", "printf", "true", ":", "wait", "sleep", "exit", "for", "done", "fi", "esac", "}"}
FILTERS = {"head": 0, "tail": 0, "cat": 0, "sort": 0, "uniq": 0, "wc": 0, "cut": 1, "sed": 1, "awk": 1, "tr": 2, "tee": 9}
SEARCHES = {"grep", "egrep", "ugrep", "rg"}   # these end with 1 when nothing matches
# What a shell command is made of, outside double quotes and inside them.
OUTSIDE = re.compile(r"""(?P<space>(?:\\\n|[^\S\n])+|\#[^\n]*)|(?<!<)<<-?[ ]*(?P<quote>["']?)\\?(?P<until>[A-Za-z_][\w.-]*)(?P=quote)"""
                     r"""|(?P<sign>[;&|()`"\n])|(?P<text>(?:\\.|'[^']*'|[<>]&|&>|<<<|(?!<<-?[ ]*["'\\A-Za-z_])[^\s;&|()`"'\\])+)""", re.S)
INSIDE = re.compile(r"""(?P<space>(?!))|(?P<until>(?!))|(?P<sign>["`]|\$\()|(?P<text>(?:\\.|[^"`\\$]|\$(?!\())+)""", re.S)
IMPORTED = re.compile(r"""\b(?:from|import|require\()\s*["']([^"'\s]+)["']""")   # a script that builds on one of the plugin's
SETS = re.compile(r"""(?:^|[;&\s])(\w+)=(?:"([^"$\\]*)"|'([^']*)'|([^\s;&"'$]+))""")


def spelled_out(command):
    """The command with the variables that it sets itself filled in, so that `S=/path; $S/run.sh` says what it runs."""
    command = re.sub(r"\$(?:HOME\b|\{HOME\})", "~", command)
    done = set()
    while found := next((m for m in SETS.finditer(command) if m[1] not in done), None):   # one can be made from another
        name, value = found[1], found[found.lastindex]
        done.add(name)
        used = rf"\$(?:{name}\b|\{{{name}\}})"
        command = value.join(re.split(rf'"{used}"|{used}', command))
    return command


def programs(command):
    """The programs that a shell command starts, each as a list with its arguments. Quoted text and what goes into a file are none.
    Of code that is written in the command only the interpreter is named."""
    words, open_, quoted = [], False, False   # of the command being read; whether its last word goes on; inside double quotes
    outer, documents, at = [], [], 0          # what goes on after a `)`; here-documents that begin on the next line

    def add(text):
        words[-1 if open_ else len(words):] = [(words[-1] if open_ else "") + text]

    while at < len(command):
        m = (INSIDE if quoted else OUTSIDE).match(command, at)
        at = m.end() if m else at + 1
        if not m or m["space"]:   # a quote that nothing closes is skipped
            open_ = open_ and not m
        elif m["until"]:
            documents.append((m["until"], any(re.fullmatch(SHELL, w) for w in words)))
            open_ = False
        elif m["text"]:
            add(re.sub(r"""\\(["$`\\])""" if quoted else r"\\(.)|'([^']*)'", lambda x: "".join(filter(None, x.groups())), m["text"], flags=re.S))
            open_ = True
        elif m["sign"] == '"':
            add("")
            open_, quoted = True, not quoted
        elif m["sign"] in ("$(", "(", "`") and not (m["sign"] == "`" and outer and outer[-1][0] == "`"):
            before = words[-1][-1:] if open_ else ""
            kind = m["sign"] if m["sign"] != "(" else "=" if before == "=" else "$(" if before in ("$", "<", ">") and before else "("
            if kind == "(":   # a group, or the name of a function
                yield from started(words)
                words, open_ = [], False
            outer.append((kind, words, open_, quoted))
            words, open_, quoted = [], False, False
        elif m["sign"] in (")", "`"):
            if not outer:   # a pattern of `case`
                words, open_ = [], False
                continue
            kind, *rest = outer.pop()
            if kind != "=":   # a list of values
                yield from started(words)
            words, open_, quoted = rest
            if kind != "(":
                add("$()")
                open_ = True
        elif not (outer and outer[-1][0] == "="):
            yield from started(words)
            words, open_ = [], False
            while m["sign"] == "\n" and documents:
                until, runs = documents.pop(0)   # commands only when a shell reads it
                end = re.compile(rf"^\t*{re.escape(until)}$", re.M).search(command, at)
                if runs:
                    yield from programs(command[at:end.start() if end else None])
                at = end.end() if end else len(command)
    for rest in (words, *(o[1] for o in outer)):
        yield from started(rest)


def started(words):
    """The program that the words of one simple command come to, behind `timeout 60`, `X=1`, `bash` and the like."""
    by, value = "", False   # what leads to it, and whether the next word is the value of an option
    for n, word in enumerate(words):
        if value:
            value = False
        elif by and VALUED.fullmatch(f"{by} {word}"):
            value = True
        elif by.endswith("sh") and re.fullmatch(r"-\w*c", word):
            yield from programs(" ".join(words[n + 1:n + 2]))
            return
        elif by and STARTS_NOTHING.fullmatch(f"{by} {word}"):   # a check, code, a module, or a question where it is
            yield [by]
            return
        elif STARTER.fullmatch(word):
            by = word.rsplit("/", 1)[-1]
        elif not re.match(r"\w+=", word) and not (by and re.fullmatch(r"-.*|[\d.]+[smhd]?|run", word)):
            yield [word, *words[n + 1:]]
            return


def scripts_of(names):
    """The path of a file in an installed copy of one of these plugins."""
    either = "|".join(map(re.escape, names))
    return re.compile(rf"(?:.*/(?P<a>{either})/\d[^/]*|.*/plugins/marketplaces/(?:.*?/)?(?P<b>{either}))/(?:skills/(?P<skill>[^/]+)/)?.+")


def ran(command, scripts, commands):
    """[(plugin, skill or None, what it ran, its place in `programs`)]: what a shell command starts of the plugins with these scripts
    and {command: plugin}."""
    found, inside = [], ""
    for n, words in enumerate([*programs(command), *([path] for path in IMPORTED.findall(command))]):
        if words[0] == "cd":
            inside = os.path.join(inside, *words[1:2])
        # A script beside the skill is run by its bare name, so `cd <the skill's folder>` tells whose it is.
        path = os.path.normpath(os.path.join(inside, words[0])) if re.search(r"/|\.\w+$", words[0]) and not words[0].startswith("~") else words[0]
        if m := scripts.fullmatch(path):
            found.append((m["a"] or m["b"], m["skill"], " ".join([path, *words[1:]]), n))
        elif words[0] in commands:
            found.append((commands[words[0]], None, " ".join(words), n))
    return found


WRONG = r"(?i)error|fail|refus|denied|blocked|cannot|invalid|no such|not found|unbound|needs |must |missing|usage:"   # how a failure sounds
CODE = r"\$(?:\?|\{(?:PIPESTATUS|pipestatus)\b[^}]*\})"   # the exit code of what ran before


def plain(words):
    """The words of a command without what sends its output elsewhere."""
    rest, kept = iter(words), []
    for word in rest:
        if to := re.fullmatch(r"(?:\d*|&)[<>]{1,2}(.*)", word):
            to[1] or next(rest, None)
        else:
            kept.append(word)
    return kept


def harmless(words, code, silent=True):
    """Whether this program cannot be the one that made a call end with this exit code. `silent`: the call printed nothing."""
    name, *rest = plain(words) or [":"]   # after a `)` only the place of the output can follow
    name, given = name.rsplit("/", 1)[-1], sum(not re.fullmatch(r"[-+].*|\d+", w) for w in rest)
    if name in SEARCHES:   # one that leaves lines out ends with 1 only when it passed none on
        return given <= 1 and (code != 1 or not silent and any(re.fullmatch(r"-\w*v\w*", w) for w in rest))
    return name in PRINTS or given <= FILTERS.get(name, -1)


def ended(every, code, silent=True):
    """The place of the program that made these, one after the other, end with this exit code: the last that can have."""
    return max((n for n, words in enumerate(every) if not harmless(words, code, silent)), default=-1)


def kept(command):
    """{variable: [how many programs had run when it took their exit code]}, for each `rc=$?`."""
    found = defaultdict(list)
    for m in re.finditer(rf'(?:^|[;&|(){{}}\n]|\b(?:then|else|do|local))\s*(\w+)="?{CODE}', command):   # not the `rc=` of `echo rc=$?`
        found[m[1]].append(len(list(programs(command[:m.start()]))))
    return found


def printed(command, places, said):
    """Whether an `echo` in a shell command shows that what ran at one of these places in `programs` did not end with 0."""
    if not re.search(CODE, command):
        return False
    codes, every = kept(command), list(programs(command))
    is_code = "|".join([CODE, *(rf"\$(?:{x}\b|\{{{x}\}})" for x in codes)])
    for at, words in enumerate(every):
        parts = re.split(rf"({is_code}|\$\w+|\$\{{[^}}]*\}}|\$\(\))", " ".join(plain(words)[1:])) if words[0] == "echo" else []
        if shown := [x for x in parts if re.fullmatch(is_code, x)]:
            # A value can hold spaces, but without a word such as `rc=` beside it any line that ends with a number would do.
            value = r".{0,200}" if any(re.search("[A-Za-z]", x) for x in parts if x[:1] != "$") else r"\S{0,99}"
            line = "".join(r"(\d+)" if x in shown else value if x[:1] == "$" else re.escape(x) for x in parts)
            lines, same = [m.groups() for m in re.finditer(rf"(?m)^{line}$", said)], [n for n, w in enumerate(every) if w == words]
            if len(lines) == len(same):   # else it is in a loop, and each line can be the one
                lines = [lines[same.index(at)]]
            for name, code in (pair for found in lines for pair in zip(shown, found)):
                before = max((n for n in codes.get(name.strip("${}"), ()) if n <= at), default=at)
                if code != "0" and ended(every[:before], int(code)) in places:
                    return True
    return False


def at_fault(command, places, what, name, error):
    """Whether a failed shell command failed in what it ran of the plugin: these commands, at these places in `programs`. Only when the
    call tells so. Nothing that can fail ran after them, their own exit code was printed, or a line of theirs says what went wrong."""
    if printed(command, places, error):
        return True
    own = "|".join(re.escape(w.split()[0].rsplit("/", 1)[-1]) for w in what)
    if any(re.search(WRONG, x) for x in re.findall(rf"(?m)^(?:.*/)?(?:{own})(?: [\w-]+)*: .*", error)) or re.search(
            rf"(?m)^ *File \"[^\"]*/(?:{re.escape(name)}/|(?:{own})\")", error):   # a crash in its files
        return True
    code, every = int(re.match(r"Exit code (\d+)", error)[1]), list(programs(command))
    if code == 141:   # `head` had read enough
        return False
    if every and every[-1][0] == "exit" and (at := kept(command).get(" ".join(every[-1][1:]).strip("${}"))):   # `demo; rc=$?; ...; exit $rc`
        every = every[:at[-1]]
    return ended(every, code, silent=not error.partition("\n")[2].strip()) in places


def steps(command, name):
    """Yield "begin" and "finish" as a shell command begins and ends runs of this skill on the plugin."""
    loops = {}   # {"$p": the words of `for p in ...`}
    own = {m[1] for m in re.finditer(r"""([\w-]+)\s*(?:\(\))?\s*\{[^}]*?\b(?:plugin-tuneup|tuneup\.py)["']?\s+"?\$[@*]""", command)}   # `T() { tuneup.py "$@"; }`
    for words in programs(command):
        if words[0] == "for" and words[2:3] == ["in"]:
            loops[f"${words[1]}"] = loops[f"${{{words[1]}}}"] = words[3:]
        elif (words[0] in own or re.search(r"(?:^|/)(?:plugin-tuneup|tuneup\.py)$", words[0])) and words[1:2] in (["begin"], ["finish"]):
            if any(re.fullmatch(rf"{re.escape(name)}(?:[@:/].*)?", w) for word in words[2:] for w in loops.get(word, [word])):
                yield words[1]


def installs(target):
    """[(time, version)] of the versions in the plugin cache, oldest first. The time is a file's: the folder's own changes
    when the version is replaced, because Claude Code then leaves a mark in it."""
    def came(folder):
        return next(f for f in (folder / ".claude-plugin/plugin.json", folder / "package.json", folder) if f.exists()).stat().st_mtime
    return sorted((datetime.fromtimestamp(came(p), timezone.utc).isoformat(timespec="seconds"), p.name)
                  for p in (target.root.parent if target.repo is not None else target.root).glob("[0-9]*") if p.is_dir())


def hook_marks(target):
    """(names of the scripts its hooks run, how their words can begin, fixed texts in them). A transcript numbers the hook that
    blocked a call but does not name it, so the text is what tells whose it was."""
    declared = json.dumps(read_json(target.root / "hooks/hooks.json"))
    named = {w for w in re.findall(r"[\w.-]+", declared.replace("CLAUDE_PLUGIN_ROOT", "")) if len(w) > 3}
    scripts = {} if target.part else {p.name: p for p in target.files() if p.name in named and p.suffix in (".py", ".sh", ".js", ".mjs", "")}
    if scripts and set(scripts) <= set(target.commands()):   # a bare shim: the code behind it is what speaks
        scripts |= {p.name: p for p in target.files() if p.suffix in (".py", ".js", ".mjs") and not is_test(p.relative_to(target.root))}
    texts = set()
    for path in scripts.values():
        # What a script fills in when it speaks cuts its text: `{name}` and `%s`, `$name` and `$(command` in a shell.
        texts |= {m.strip() for m in re.split(r"[\"'`{}\\\n]|\$\(?\w*|%[sd]", path.read_text(errors="replace")) if len(m) >= 30 and " " in m.strip()}
    return sorted(scripts), (f"{target.name}: ",) if scripts else (), sorted(texts)


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text") or "" for b in content or [] if isinstance(b, dict))


# How the answer to a call begins that a hook, a permission, the user or Claude Code stopped before it ran.
STOPPED = re.compile(r"(?:<tool_use_error>)?(?:\w+:\S+ hook error:|This call has not run|The user doesn't want|Permission (?:for|to use) |The server-side auto"
                     r"|This is not a judgement|Concurrent subagent limit|\[Tool call )")
ENDED = re.compile(r"<tool-use-id>(\S+?)</tool-use-id>(?:(?!</task-notification>).)*?exit code ([1-9]\d*)\)?</summary>", re.S)   # in the background
HOOK_ERROR = re.compile(r"(\w+(?::\w+)?) hook error: (?:\[[^\]]*\]:?\s*)?")   # a block names the hook's number, a denial does not


def unwrap(said):
    """The words in a hook's output: plain text, a list of texts, or its JSON answer."""
    if isinstance(said, str) and said.startswith("{"):
        with contextlib.suppress(ValueError):
            said = json.loads(said)
    if isinstance(said, dict):
        said = said.get("blockingError") or said.get("reason") or said.get("systemMessage") or said.get("hookSpecificOutput") or said
    if isinstance(said, dict):
        said = said.get("additionalContext") or said.get("permissionDecisionReason") or json.dumps(
            {k: v for k, v in said.items() if not k.startswith("updated")})   # a command that it changed is the agent's text
    return " ".join(said) if isinstance(said, list) else str(said)


TYPED = re.compile(rb'"type":\s*"(?:user|queued_command)"')
SLASH = re.compile(r"\s*(?:<command-message>[^<]*</command-message>\s*)?<command-name>/?([^<\s]+)</command-name>")


def message_of(row):
    """(who, words) of a message to the agent: `user` typed it, a `script`, a `schedule` or the `harness` sent it. ("", "") for other rows."""
    content, queued = (row.get("message") or {}).get("content"), row.get("attachment") or {}
    source, turn = row.get("promptSource"), row.get("turnOrigin")
    if queued.get("type") == "queued_command":   # it came while the agent worked
        origin = queued.get("origin")
        content, source = queued.get("prompt"), "queued" if (origin.get("kind") if isinstance(origin, dict) else origin) == "human" else "system"
    elif row.get("type") != "user":
        return "", ""
    said = text_of(content).strip()
    if not said or row.get("isSidechain"):
        return "", ""
    if row.get("wakeupSource") or turn == "scheduled":
        return "schedule", said
    if turn == "sdk" or source == "sdk" and turn != "human":
        return "script", said
    typed = source in ("typed", "queued", "sdk") or not source and turn in (None, "human") and not NOT_TYPED.match(said)
    return "user" if typed and not row.get("isMeta") else "harness", said


LOADS = re.compile(rb'<command-name>/reload-plugins<|"hookName":\s*"SessionStart:(?:startup|resume)"|"type":\s*"cost-state"')
BASE = re.compile(r"Base directory for this skill: \S*?/plugins/cache/\S+")   # what Claude Code writes when it loads a skill


def loads(path):
    """[time] at which a session took the plugins that were installed then: its start, and each time it was resumed or told to
    reload them. A resume shows in a hook that runs at the start, else in the costs: Claude Code writes them down when it ends, so a
    message after them is for a new process. At a /fork it writes them too, but a row of the kind `system` follows."""
    found, ended = [], False
    with contextlib.suppress(OSError), open(path, "rb") as lines:
        for line in lines:
            if found and not ended and not LOADS.search(line):
                continue
            with contextlib.suppress(ValueError):
                row = json.loads(line)
                kind, said, at = row.get("type"), message_of(row)[1], re.search(rb'"timestamp":\s*"([^"]+)', line)
                hook = str((row.get("attachment") or {}).get("hookName")).startswith(("SessionStart:startup", "SessionStart:resume"))
                typed = SLASH.match(said)
                if at and (not found or hook or ended and said or typed and typed[1] == "reload-plugins"):
                    found.append(at[1].decode())
                ended = kind == "cost-state" or ended and not (hook or said or kind == "system")
    return sorted(found)


def came_next(lines, n, ident):
    """The tool the agent used after its call `ident` was blocked, which line `n` of the transcript says."""
    def calls(line):
        if b'"tool_use"' in line:
            with contextlib.suppress(ValueError):
                message = json.loads(line).get("message") or {}
                for block in message.get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        yield message.get("id"), block["id"], (block.get("name"), block.get("input") or {})

    # The call itself can stand after the line that says it was blocked.
    blocked = next((c for line in lines if ident.encode() in line for c in calls(line) if c[1] == ident), (None,) * 3)
    for line in lines[n + 1:]:
        for message, call, asked in calls(line):
            if call == ident or message and message == blocked[0]:   # asked for in the same breath, before it knew
                continue
            return "the same call again" if asked == blocked[2] else asked[0]
        if TYPED.search(line):
            with contextlib.suppress(ValueError):
                who, said = message_of(json.loads(line))
                if who not in ("", "harness") or said.startswith("[Request interrupted"):
                    break
    return "nothing more in that turn"


def scan(job):
    """What one transcript file says about the target."""
    path, loaded, since, name, part, versioned, commands, installed, (scripts, begins_with, texts), instead = job
    needles = [w.encode() for w in {name, *commands}]
    data = Path(path).read_bytes()
    calls, prompts, replies, hooks, by_hand = {}, {}, {}, {}, {}
    seen = {"path": path, "calls": calls, "prompts": prompts, "replies": replies, "hooks": hooks, "by hand": by_hand,
            "runs": [], "scripted": False}   # runs: [[begin, finish]] of this skill on the target
    if not instead and not any(w in data for w in needles) and not (scripts and b"hook" in data):
        return seen
    def installed_by(at):
        return next((v + "?" for came, v in reversed(installed) if came < at), f"before {installed[0][1]}" if installed else "?")

    loaded = list(loaded) or loads(path)   # a subagent has what its session loaded, not what was installed when it began
    version = installed_by(loaded.pop(0)) if loaded else "?"
    if entry := re.search(rb'"entrypoint":\s*"([\w-]+)"', data):
        seen["scripted"] = entry[1].startswith(b"sdk")

    def ours(skill):
        return skill in (part or name, f"{name}:{part}") or not part and skill.startswith(f"{name}:")

    def spoke(said):   # the plugin's name further on is somebody else's word about it
        return said.startswith(begins_with) or any(x in said for x in texts)

    installed_at, theirs = scripts_of([name]), {} if part else dict.fromkeys(commands, name)
    lines, used, stopped = data.splitlines(), False, False   # used: since the user's last message
    for n, line in enumerate(lines):
        if (b"tool_result" not in line and b"</task-notification>" not in line and b'"hook_' not in line and not any(w in line for w in needles)
                and not (instead and b'"tool_use"' in line) and not (used and TYPED.search(line))):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        kind, when = row.get("type"), row.get("timestamp") or ""
        if kind not in ("user", "assistant", "attachment"):
            continue
        while loaded and when >= loaded[0]:
            version = installed_by(loaded.pop(0))
        if (base := BASE.search(text_of((row.get("message") or {}).get("content")))) and (found := versioned.search(base[0])):
            version = found[1]
        content = (row.get("message") or {}).get("content")
        for block in content if b"tuneup" in line and isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                for step in steps(spelled_out(str((block.get("input") or {}).get("command") or "")), name):
                    going = bool(seen["runs"]) and seen["runs"][-1][1] == "~"   # later than any time
                    if step == "begin" and not going:   # on an open run `begin` goes on with it
                        seen["runs"].append([when, "~"])
                    elif step == "finish" and going:   # else it closes a run that a subagent began
                        seen["runs"][-1][1] = when
        if when < since:
            continue
        if b"</task-notification>" in line:   # how a call in the background ended
            for ident, code in ENDED.findall(text_of(content or (row.get("attachment") or {}).get("prompt"))):
                if c := calls.get(ident):
                    c["error" if at_fault(c["shell"], c["places"], c["what"], name, f"Exit code {code}") else "beside"] = f"Exit code {code}"
        who, words = message_of(row)
        if kind == "attachment" and not who:
            hook = row.get("attachment") or {}
            said = hook.get("blockingError") or hook.get("content") or hook.get("stdout") or hook.get("stderr")
            if not said or not str(hook.get("type")).startswith("hook_"):
                continue
            by_name, ident = any(x in str(hook.get("command")) for x in scripts), hook.get("toolUseID") or row.get("uuid")
            # A list holds what several hooks said, one text each.
            if said := " ".join(x for x in map(unwrap, said if isinstance(said, list) else [said]) if by_name or spoke(x)):
                did = "blocked" if "blocking" in hook["type"] else "failed" if hook.get("exitCode") else "said"
                hooks[ident] = {"when": when, "version": version, "did": f"{hook.get('hookName') or hook.get('hookEvent')} {did}", "text": said,
                                "ms": hook.get("durationMs"), "next": came_next(lines, n, ident) if did == "blocked" else None}
            continue
        typed = SLASH.match(words)
        if typed and ours(typed[1]):   # no tool call is written for it
            calls[row.get("uuid")] = {"when": when, "what": [typed[1]], "version": version, "error": None, "scheduled": who == "schedule"}
            args = re.search(r"<command-args>(.*?)</command-args>", words, re.S)
            words = f"/{typed[1]} {args[1] if args else ''}"
        elif typed:   # a command of something else, such as /clear, says nothing about this one
            who = ""
        stopped |= used and words.startswith("[Request interrupted")
        if who == "user" and not seen["scripted"]:
            said = ("(stopped it) " if stopped else "") + " ".join(words.split())
            if any(w.decode() in words for w in needles):
                prompts[row.get("uuid")] = (when, said)
            elif used:
                replies[row.get("uuid")] = (when, said)
            used = stopped = False
        used |= bool(typed and ours(typed[1]))
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                given = block.get("input") or {}
                command = spelled_out(str(given.get("command") or ""))
                skill = str(given.get("skill") or given.get("subagent_type") or "")
                if ours(skill):
                    what = [skill]
                elif mine := [x for x in ran(command, installed_at, theirs) if not part or x[1] == part]:
                    what = [x[2] for x in mine]   # one call can run several
                elif block.get("name", "").startswith(f"mcp__plugin_{name}_"):
                    what = [block["name"]]
                else:
                    if instead and (m := instead.search(command or block.get("name", ""))):
                        by_hand[block["id"]] = (when, m[0])
                    continue
                named = versioned.search(what[0].split()[0])   # one that is run by its path can be another version than the session's
                calls[block["id"]] = {"when": when, "what": what, "version": named[1] if named else version, "error": None,
                                      "shell": command, "places": [x[3] for x in mine] if command else []}
                used = True
            elif block.get("type") == "tool_result" and not block.get("is_error"):
                c, said = calls.get(block.get("tool_use_id")), text_of(block.get("content"))
                if c and c["shell"] and printed(c["shell"], c["places"], said):   # what ran last ended well
                    c["error"] = said
            elif block.get("type") == "tool_result":
                error, ident = text_of(block.get("content")) or "error", block.get("tool_use_id")
                if c := calls.get(ident):   # what a shell command itself did wrong begins with its exit code
                    code = re.match(r"Exit code (\d+)", error)
                    if not (code if c["shell"] else not STOPPED.match(error)):
                        c["stopped"] = error
                    elif c["shell"] and not at_fault(c["shell"], c["places"], c["what"], name, error):
                        c["beside"] = error
                    else:
                        c["error"] = error
                if (m := HOOK_ERROR.match(error)) and spoke(error[m.end():]):
                    hooks[ident] = {"when": when, "version": version, "did": f"{m[1]} blocked", "text": error[m.end():],
                                    "ms": None, "next": came_next(lines, n, ident)}
    return seen


def short(what):
    """The command without its paths and values, so that equal uses count as one. A script carries the name of its skill."""
    words = what.split()
    if words[1:2] == ["-C"]:
        del words[1:3]
    skill = re.search(r"/skills/([\w-]+)/", words[0])
    first = (skill[1] + "/" if skill else "") + words[0].rsplit("/", 1)[-1]
    return " ".join([first, *(w for w in words[1:2] if re.fullmatch(r"[a-z][\w-]*", w))])


def alike(text):
    """The text without the numbers and paths that differ each time."""
    return re.sub(r"\d+", "N", re.sub(r"(?<!\w)~?/[\w.~-]\S*|[\w.@-]+/[\w.@-]+/\S*", "<path>", " ".join(text.split())))


def reason(error, commands):
    """The line of a failure that says what went wrong: one of the commands' own, else the first that sounds like it."""
    lines = [x.strip() for x in error.splitlines() if x.strip()]
    code = lines.pop(0) + ": " if lines and lines[0].startswith("Exit code") else ""
    own = [x for x in lines if x.startswith(tuple(f"{c}:" for c in commands))]
    bad = [x for x in lines if re.search(rf"{WRONG}|not ", x)]
    return code + alike((own or bad or lines[-1:] or [""])[0])[:140]


def session_of(path):
    """The session that a transcript file belongs to: its own, or that of the subagent's parent."""
    return str(path).split("/subagents/")[0].removesuffix(".jsonl")


def transcripts(projects, since):
    """The files written to since then, each as the place it has under `projects`."""
    stamp = datetime.fromisoformat(since).timestamp()
    # Folder names begin with a dash, like an option, so a place begins with a dot.
    return [f"./{p.relative_to(projects)}" for p in projects.rglob("*.jsonl") if p.stat().st_mtime >= stamp]


def groups(rows, most, notes=None):
    """Print {what: [(time, place)]}, the ones seen in most sessions first, each with its newest place and its note."""
    def sessions(found):
        return len({session_of(place) for _, place in found})
    for what, found in sorted(rows.items(), key=lambda r: (-sessions(r[1]), -len(r[1])))[:most]:
        print(f"  {len(found)}x in {sessions(found)} session(s) {what}\n      {max(found)[1]} {max(found)[0]}"
              + (f"\n      {notes[what]}" if notes and what in notes else ""))
    if len(rows) > most:
        print(f"  {len(rows) - most} more kinds")


def asked(path):
    """(time, words) of the first message in a transcript: for a subagent, what it was started for."""
    with open(path, "rb") as lines:
        for line in lines:
            if b'"user"' in line:
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    if row.get("type") == "user":
                        return row.get("timestamp") or "", text_of((row.get("message") or {}).get("content"))
    return "", ""


TEMPORARY = re.compile(r"\./(?:-private)?-(?:tmp|var-folders)[-/]")   # the folder of a session is named after where it ran


def evidence(target, since, excluded, projects, instead=None):
    every = transcripts(projects, since)
    same = (since, target.name, target.part, re.compile(rf"/{re.escape(target.name)}/(\d[\w.+-]*)/"), target.commands(), installs(target), hook_marks(target), instead)
    rows, left_out, tests, scripted = {"calls": {}, "prompts": {}, "replies": {}, "hooks": {}, "by hand": {}}, set(), set(), set()
    gone = set()   # the calls and messages left out
    sessions = list(dict.fromkeys(map(session_of, every)))
    with ProcessPoolExecutor() as pool:
        loaded = dict(zip(sessions, pool.map(loads, [projects / f"{s}.jsonl" for s in sessions], chunksize=8)))
        found = dict(zip(every, pool.map(scan, [(str(projects / place), loaded[session_of(place)], *same) for place in every], chunksize=8)))
    mains = {f"{s}.jsonl" for s in sessions}   # the other files are subagents'
    runs = {session_of(place): seen["runs"] for place, seen in found.items() if place in mains}

    def in_a_run(session, when):
        return next((run for run in runs.get(session, ()) if run[0] <= when <= run[1]), None)

    # The work on the plugin is no use of it: in a session what it did from `begin` to `finish`, and a subagent when it began the run
    # or was started in that time for this plugin. What the session and the other subagents did besides is real.
    for place, seen in found.items():
        whole, own, main = session_of(place), Path(place).stem, place in mains
        session, helped = whole.rsplit("/", 1)[-1], not main and bool(seen["runs"])
        if not main and runs.get(whole):
            when, asked_for = asked(projects / place)
            helped |= target.name in asked_for and bool(in_a_run(whole, when))
        out = session if session in excluded else own if own in excluded or helped else ""
        left_out |= {out} - {""}
        for kind in rows:
            for ident, what in seen[kind].items():   # a continued session repeats the end of the one before it
                run = main and not out and in_a_run(whole, what["when"] if isinstance(what, dict) else what[0])
                if run:
                    left_out.add(f"{session} from {run[0][:16]}" + (f" to {run[1][:16]}" if run[1] != "~" else " on"))
                if run or out:
                    gone.add(ident)
                    continue
                rows[kind].setdefault(ident, (session, place, what))
                (tests if TEMPORARY.match(place) else scripted if seen["scripted"] else set()).add(session)
    calls, prompts, replies, hooks, by_hand = ([x for ident, x in found.items() if ident not in gone and x[0] not in tests] for found in rows.values())
    print(f"transcripts: {projects}, {len(every)} files; a subagent counts as its session")
    used = {c[0] for c in calls}
    print(f"{target.key} since {since}: {len(calls)} uses in {len(used)} sessions, " + (
        f"hooks not counted, as they belong to the whole plugin: `evidence {target.name}`" if target.part else
        f"and its hooks acted {len(hooks)} times in {len({h[0] for h in hooks})}"))
    if left_out:
        print(f"left out, as they worked on it or were excluded: {', '.join(sorted(left_out))}")
    if wakes := sum(c.get("scheduled", False) for _, _, c in calls):
        print(f"started by a schedule, not by a person: {wakes} of these uses")
    if tests:
        print(f"left out, as they ran in a temporary folder and so were tests: {len(tests)} sessions")
    if scripted := scripted & {x[0] for x in [*calls, *hooks, *by_hand]}:
        print(f"started by a script (`claude -p` or the SDK), so judge whether they are real use: {len(scripted)} sessions, "
              + ", ".join(sorted(scripted)[:5]) + (" and more" if len(scripted) > 5 else ""))
    per = defaultdict(lambda: [0, 0, 0, set()])
    for session, _, c in calls:
        per[c["version"]][0] += 1
        per[c["version"]][1] += bool(c["error"])
        per[c["version"]][3].add(session)
    for session, _, h in hooks:
        per[h["version"]][2] += 1
        per[h["version"]][3].add(session)
    print("\nversion loaded: uses, failures, hook actions, sessions   (1.2? = taken from what was installed when the session last loaded its plugins;"
          " before 1.2 = older than every version still on this machine)")
    for version, (uses, failures, acts, sessions) in sorted(
            per.items(), key=lambda v: ([int(x) for x in re.findall(r"\d+", v[0])], not v[0].startswith("before"))):
        print(f"  {version}: {uses}, {failures}, {acts}, {len(sessions)}")
    if calls:
        print("\nuses: " + ", ".join(f"{what} {n}" for what, n in Counter(short(what) for _, _, c in calls for what in c["what"]).most_common(20))
              + "   (one call that runs several counts for each)")
    failed, beside, stopped, acted, then = (defaultdict(list) for _ in range(5))
    for _, place, c in calls:
        if error := c["error"] or c.get("beside") or c.get("stopped"):
            what = list(dict.fromkeys(map(short, c["what"])))
            (failed if c["error"] else beside if c.get("beside") else stopped)[f"{' + '.join(what)}: {reason(error, [w.split()[0].rsplit('/', 1)[-1] for w in what])}"].append((c["when"], place))
    for _, place, h in hooks:
        what = f"{h['did']}: {alike(h['text'])[:140]}"
        acted[what].append((h["when"], place))
        if h["next"]:
            then[what].append(h["next"])
    if failed:
        print("\nfailures (a non-zero exit can be a normal answer), with the newest one:")
        groups(failed, 25)
    if beside:
        print("\nfailed calls that ran something else after it, which is more likely what failed (read them for one of the plugin's own), "
              f"so not counted as failures ({sum(map(len, beside.values()))}):")
        groups(beside, 50)
    if stopped:
        print(f"\nstopped by a hook, a permission, the user or the end of the task, so counted as uses and not as failures ({sum(map(len, stopped.values()))}):")
        groups(stopped, 10)
    if acted:
        print("\nwhat its hooks did (one that stayed silent leaves no trace), with the newest one, and what the agent did right after a block:")
        groups(acted, 20, {what: "then: " + ", ".join(f"{did} {n}" for did, n in Counter(after).most_common()) for what, after in then.items()})
        if took := sorted(h["ms"] for _, _, h in hooks if h["ms"] is not None):
            print(f"  time taken, known for {len(took)}: {took[len(took) // 2]} ms in the middle, {took[int(len(took) * .95)]} ms for the slowest twentieth")
    if instead:
        found = defaultdict(list)
        for _, place, (when, command) in by_hand:
            found[" ".join(command.split())[:80]].append((when, place))
        sessions = {x[0] for x in by_hand}
        print(f"\ncommands and tools that match, without the plugin: {len(by_hand)} in {len(sessions)} sessions, "
              f"{len(sessions - used)} of which never used it (read some: a match need not be its job)")
        groups(found, 20)
    for what, typed in (("that names it", prompts), ("next, after a turn that used it", replies)):
        print(f"\nwhat the user typed {what} ({len(typed)}, newest 20):")
        for (when, text), place in sorted((p, place) for _, place, p in typed)[-20:]:
            print(f"  {when} {place}: {text[:220]}")


def around(path, when, rows):
    """The conversation in one transcript file around a moment, cut to what fits a line or two each."""
    seen = []
    for raw in path.read_text(errors="replace").splitlines():
        with contextlib.suppress(ValueError):
            row = json.loads(raw)
            content = (row.get("message") or {}).get("content")
            if row.get("type") not in ("user", "assistant") or not content:
                continue
            for block in [{"type": "text", "text": content}] if isinstance(content, str) else content:
                kind = block.get("type")
                said = {"text": block.get("text"), "tool_use": f"{block.get('name')} {json.dumps(block.get('input'), ensure_ascii=False)}",
                        "tool_result": text_of(block.get("content"))}.get(kind)
                if said:
                    seen.append((row.get("timestamp") or "", row["type"] if kind == "text" else "ERROR" if block.get("is_error") else kind,
                                 " ".join(said.split())))
    at = next((i for i, s in enumerate(seen) if s[0] >= when), len(seen))
    for moment, who, said in seen[max(0, at - rows):at + rows]:
        print(f"{'>' if moment == when else ' '} {moment[:19]} {who}: {said[:500]}" + (f" [{len(said) - 500} more]" if len(said) > 500 else ""))


# ---- the ledger

def folder(key):
    return state_dir() / key.replace("/", "--")


@contextlib.contextmanager
def ledger(key, write=True):
    """The target's record; saved when the block ends. Locked, as several agents may add to it at once."""
    where = folder(key)
    if not write:
        yield read_json(where / "ledger.json")
        return
    where.mkdir(parents=True, exist_ok=True)
    with open(where / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = where / "ledger.json"
        data = json.loads(path.read_text()) if path.exists() else {"target": key, "runs": [], "items": []}
        yield data
        fresh = path.with_suffix(".new")
        fresh.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
        fresh.replace(path)


def open_run(data):
    if not data.get("runs") or data["runs"][-1].get("end"):
        raise Fail("no run is open; start one with `plugin-tuneup begin`")
    return data["runs"][-1]


def line(item):
    more = [item.get(k) for k in ("version", "pr") if item.get(k)]
    notes = "".join(f"\n      {k}: {item[k]}" for k in ("why", "evidence") if item.get(k))
    return f"  {item['id']} {item['status']} [{item['kind']}] {item['title']}" + (f"  ({', '.join(more)})" if more else "") + notes


def kind_of(run):
    return run["depth"] + (f" sweep for {run['only']}" if run.get("only") else "")


def section(title, items):
    if items:
        print(f"\n{title}\n" + "\n".join(line(i) for i in items))


def begin(target, depth, since, only=None):
    with ledger(target.key) as data:
        items, runs = data["items"], data["runs"]
        # A sweep for one thing did not look for the other, so a run starts from the last one that looked for the same.
        last = next((r for r in reversed(runs) if r.get("end") and r.get("only") in (None, only)), None)
        if runs and not runs[-1].get("end"):
            run = runs[-1]
            if only and run.get("only") != only:
                raise Fail(f"run {run['n']}, {kind_of(run)}, is still open since {run['start']}; finish it first")
            print(f"run {run['n']}, {kind_of(run)}, is still open since {run['start']}; going on with it")
        else:
            start = since or (last["start"] if last else now(days_ago=WINDOW))
            run = {"n": len(runs) + 1, "start": now(), "version": target.version(), "since": start, "measures": {},
                   "depth": depth or ("quick" if last else "full"), "only": only}
            runs.append(run)
            print(f"run {run['n']} of {target.key} at version {run['version']}, {kind_of(run)}")
        if last:
            print(f"last run: {day(last['start'])}, version {last['version']} -> {last['end_version']}")
        print(f"sessions to look at: since {run['since']}")
    notes = folder(target.key) / f"run-{run['n']}"
    notes.mkdir(exist_ok=True)
    print(f"keep this run's notes and plan in {notes}")
    section("SHIPPED, NOT YET SEEN IN USE. Judge these first: works or failed?", [i for i in items if i["status"] == "shipped"])
    section(BUILT, [i for i in items if built(i)])
    section("OPEN from before", [i for i in items if i["status"] in OPEN and not built(i)])
    section("SETTLED. Do not bring these back without new evidence", [i for i in items if i["status"] in SETTLED])
    # A plugin with one skill has one ledger for both. It stays the plugin's when a second skill comes.
    if others := [d for p in sorted(state_dir().glob("*/ledger.json")) if (d := read_json(p)).get("items")
                  and (d["target"] == target.name if target.part else d["target"].startswith(f"{target.name}/"))]:
        print("\nOTHER LEDGERS OF THIS PLUGIN. Read them before you add: what is settled there is settled here too")
        for d in others:
            count = Counter("open" if i["status"] in OPEN else "settled" if i["status"] in SETTLED else "" for i in d["items"])
            print(f"  {d['target']}: {count['open']} open, {count['settled']} dropped or refuted: `plugin-tuneup status {d['target']}`")
    if last:
        print("\nLAST MEASURES. Count them the same way again:" + "".join(
            f"\n  {k}: {m['value']}  ({m['how']}){outdated(m)}" for k, m in last["measures"].items()) if last["measures"] else "\nThe last run measured nothing.")


BUILT = "BUILT, NOT YET IN USE. Is its pull request merged and installed? Then `set` it shipped"


def built(item):
    return bool(item.get("pr")) and item["status"] in ("confirmed", "approved", "later", "failed")


COMMON = set("all also and any are but can did does for from had has have into its not one only than that the them then there they this was when "
             "which who with".split())


def words(title):
    """What a title is about: its words without the common ones and without a plural s."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) > 2} - COMMON


def add(target, kind, title, proof, new):
    with ledger(target.key) as data:
        run = open_run(data)
        mine = words(title)
        for item in data["items"]:
            theirs = words(item["title"])
            if not new and mine and 2 * len(mine & theirs) >= len(mine | theirs):
                raise Fail(f"this looks like one that is recorded already:\n{line(item)}\n"
                           f"Same thing, with something new to say: `set` it. Not the same: add it with --new")
        item = {"id": f"T{len(data['items']) + 1}", "run": run["n"], "kind": kind, "title": title, "status": "found"}
        if proof:
            item["evidence"] = proof
        data["items"].append(item)
    print(line(item))


def set_status(target, ids, status, given):
    with ledger(target.key) as data:   # also between runs: a decision or a merge can come later
        items = {i["id"]: i for i in data["items"]}
        if given.get("title") and len(ids) > 1:
            raise Fail("a title belongs to one item")
        if missing := [i for i in ids if i not in items]:
            raise Fail(f"no such item: {', '.join(missing)}")
        for item in (items[i] for i in ids):
            need = STATUSES[status]
            # What is said about a decision or a result belongs to that one, so the text of an older one does not do.
            if need and not given.get(need) and not (item.get(need) and status in ("confirmed", item["status"])):
                raise Fail(f"{status} needs --{need}: " + {
                    "evidence": "where you saw it, a file:line, a command's output or a session",
                    "why": "the user's own words, or the reason", "version": "the version that has it"}[need])
            fresh = {k: v for k, v in given.items() if v}
            if status == "failed" and item["status"] != "failed" and "pr" in item:   # it is open again, and that pull request did not solve it
                fresh["evidence"] += f" (after {item.pop('pr')})"
            for k in ("why", "evidence"):   # the earlier proof and words stay, the newest last
                if fresh.get(k) and item.get(k):
                    fresh[k] = item[k] if f" | {item[k]}".endswith(f" | {fresh[k]}") else f"{item[k]} | {fresh[k]}"
            item.update(fresh, status=status, at=now())
            print(line(item))


def outdated(measure):
    """What to know about a measure that was taken while `evidence` counted another way, else nothing."""
    return "" if measure.get("counts") == COUNTS else (
        f"\n    taken before plugin-tuneup {COUNTS}: a count from `evidence` does not compare; count that time again, with `--since`")


def measure(target, name, value, how):
    with ledger(target.key) as data:
        run = open_run(data)
        before = next((r["measures"][name] for r in reversed(data["runs"][:-1]) if name in r["measures"]), None)
        run["measures"][name] = {"value": value, "how": how, "counts": COUNTS}
    print(f"{name}: {value}" + (f", before: {before['value']}{outdated(before)}" if before else ", the first time"))
    if before and before["how"] != how:
        print(f"counted another way than before, so not comparable: {before['how']}")


def finish(target):
    with ledger(target.key) as data:
        run = open_run(data)
        if loose := [i for i in data["items"] if i["status"] == "found"]:
            section("Neither confirmed nor refuted:", loose)
            raise Fail("settle each one first: confirmed, refuted, or later with the reason")
        run["end"], run["end_version"] = now(), target.version()
        mine = Counter(i["status"] for i in data["items"] if i["run"] == run["n"])
        print(f"run {run['n']} closed at version {run['end_version']}; new in this run: "
              + (", ".join(f"{n} {s}" for s, n in mine.items()) or "nothing"))
        section(BUILT, [i for i in data["items"] if built(i)])
        if undecided := [i for i in data["items"] if i["status"] == "confirmed" and not built(i)]:
            section("Still waiting for the user's decision:", undecided)
        if not run["measures"]:
            print("\nNothing was measured, so the next run cannot say whether it got better.")


def key_of(text):
    """The name of a target's ledger, which stays when the plugin or the skill is gone."""
    try:
        return Target(text).key
    except Fail:
        key = re.sub("@[^/:]*", "", text).replace(":", "/", 1)
        if (folder(key) / "ledger.json").exists():
            return key
        raise


def status(key):
    if key:
        with ledger(key, write=False) as data:
            if not data:
                raise Fail(f"{key} never had a run")
            for r in data["runs"]:
                measures = "".join(f"\n    {k}: {m['value']}  ({m['how']})" for k, m in r["measures"].items())
                print(f"run {r['n']} {kind_of(r)} {day(r['start'])} {r['version']} -> {r.get('end_version', 'still open')}{measures}")
            for name in STATUSES:
                section(name.upper(), [i for i in data["items"] if i["status"] == name])
        return
    had = set()
    for path in sorted(state_dir().glob("*/ledger.json")):
        data = read_json(path)
        had.add(data["target"])
        count = Counter(i["status"] for i in data["items"])
        run = data["runs"][-1]
        try:
            installed = Target(data["target"]).version()
        except Fail:
            installed = "not installed"
        print(f"{data['target']}: run {run['n']} {'closed' if run.get('end') else 'OPEN'} {day(run['start'])} at "
              f"{run.get('end_version', run['version'])}, now {installed}; " + ", ".join(f"{n} {s}" for s, n in count.items()))
    if not had:
        print("no plugin had a run yet")
    never_tuned(had)


def used_by(job):
    """The plugins that one transcript file used since then, and their skills as `plugin:skill`."""
    path, since, names, commands = job
    scripts, found = scripts_of(names), set()
    known = re.compile("|".join(map(re.escape, [*names, *commands])).encode())
    for line in Path(path).read_bytes().splitlines():
        if b'"tool_use"' not in line and b"<command-name>" not in line or not known.search(line):
            continue
        with contextlib.suppress(ValueError):
            row = json.loads(line)
            if (row.get("timestamp") or "") < since:
                continue
            if typed := SLASH.match(message_of(row)[1]):
                found.add(typed[1])
            content = (row.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_use":
                    given = block.get("input") or {}
                    found |= {str(given.get("skill") or ""), str(given.get("subagent_type") or "")}
                    if m := re.match(r"mcp__plugin_(.+?)_", block.get("name", "")):
                        found.add(m[1])
                    for plugin, skill, *_ in ran(spelled_out(str(given.get("command") or "")), scripts, commands):
                        found.add(f"{plugin}:{skill}" if skill else plugin)
    return path, {use for f in found for use in (f, f.partition(":")[0]) if use.partition(":")[0] in names}


def never_tuned(had):
    """Print the plugins that are on and had no run, most used first; of a plugin tuned skill by skill, the skills left."""
    on = read_json(config_dir() / "settings.json").get("enabledPlugins", {})
    plugins = {k.partition("@")[0]: k for k in installed_plugins() if on.get(k)}
    targets = {name: Target(whole) for name, whole in plugins.items()}
    commands = {c: name for name, t in targets.items() for c in t.commands()}
    begun = {h.partition("/")[0] for h in had}
    left = [name for name in targets if name not in begun]
    left += [f"{name}/{skill}" for name in targets if name in begun - had for skill in targets[name].skills() if f"{name}/{skill}" not in had]
    if not left:
        return
    projects = config_dir() / "projects"
    since = now(days_ago=WINDOW)
    jobs = [(str(projects / place), since, set(targets), commands) for place in transcripts(projects, since) if not TEMPORARY.match(place)]
    sessions = defaultdict(set)
    with ProcessPoolExecutor() as pool:
        for path, uses in pool.map(used_by, jobs, chunksize=16):
            for use in uses:
                sessions[use].add(session_of(path))
    print(f"\nON, AND NO RUN YET, by sessions that used it in {WINDOW} days (what only its hooks did is not counted):")
    for target in sorted(left, key=lambda t: -len(sessions[t.replace("/", ":")])):
        name = target.replace("/", ":")   # as Claude Code writes it
        plugin = targets[name.partition(":")[0]]
        only = "" if plugin.skills() or plugin.commands() or list(plugin.root.glob("agents/*.md")) else "  only hooks or servers"
        print(f"  {len(sessions[name])}  {target} {plugin.version()}  {plugins[plugin.name].partition('@')[2]}{only}")


def when(text):
    """A date or time as the UTC time it names, in the form the transcripts use."""
    moment = datetime.fromisoformat(text)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def regex(text):
    try:
        return re.compile(text)
    except re.error as why:
        raise argparse.ArgumentTypeError(f"no regular expression: {why}") from None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True, metavar="command")
    for name in ("show", "evidence", "around", "begin", "add", "set", "measure", "finish", "status"):
        c = sub.add_parser(name)
        if name in ("evidence", "around"):
            c.add_argument("--projects", type=Path, default=config_dir() / "projects", help="the folder with the transcripts")
        if name == "around":
            c.add_argument("file", type=Path, help="as evidence prints it")
            c.add_argument("time")
            c.add_argument("--rows", type=int, default=12, help="how many before and after")
            continue
        c.add_argument("target", nargs="?" if name == "status" else None)
        if name in ("evidence", "begin"):
            c.add_argument("--since", type=when, help=f"a date or time; default: the start of the last run, else {WINDOW} days ago")
        if name == "evidence":
            c.add_argument("--exclude", action="append", default=[], metavar="SESSION", help="the name of its file, or of one subagent's")
            c.add_argument("--instead", type=regex, metavar="REGEX",
                           help="shell commands or tools that do its job without it, such as 'gh pr create'")
        elif name == "begin":
            c.add_argument("--depth", choices=("quick", "full"), help="default: full for a first run, else quick")
            c.add_argument("--only", choices=SWEEPS, help="a sweep for one thing")
        elif name == "add":
            c.add_argument("kind", choices=KINDS)
            c.add_argument("title")
            c.add_argument("--evidence")
            c.add_argument("--new", action="store_true", help="not the same as the recorded one it looks like")
        elif name == "set":
            c.add_argument("ids", nargs="+", metavar="id")
            c.add_argument("status", choices=STATUSES)
            for option, about in SAID.items():
                c.add_argument(f"--{option}", help=about)
        elif name == "measure":
            c.add_argument("name")
            c.add_argument("value")
            c.add_argument("--how", required=True)
    a = p.parse_args()
    if a.cmd == "around":
        around(a.projects / a.file, a.time, a.rows)
        return
    if a.cmd == "status":
        status(a.target and key_of(a.target))
        return
    target = Target(a.target)
    if a.cmd == "show":
        show(target)
    elif a.cmd == "evidence":
        with ledger(target.key, write=False) as data:
            since = a.since or (data["runs"][-1]["since"] if data.get("runs") else now(days_ago=WINDOW))
        evidence(target, since, set(a.exclude), a.projects, a.instead)
    elif a.cmd == "begin":
        begin(target, a.depth, a.since, a.only)
    elif a.cmd == "add":
        add(target, a.kind, a.title, a.evidence, a.new)
    elif a.cmd == "set":
        set_status(target, a.ids, a.status, {k: getattr(a, k) for k in SAID})
    elif a.cmd == "measure":
        measure(target, a.name, a.value, a.how)
    elif a.cmd == "finish":
        finish(target)


if __name__ == "__main__":
    try:
        main()
    except Fail as e:
        sys.exit(f"plugin-tuneup: {e}")
    except BrokenPipeError:
        os._exit(0)
