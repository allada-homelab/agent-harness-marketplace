#!/usr/bin/env python3
"""plugin-tuneup: the facts and the memory behind the plugin-tuneup skill.

A target is a plugin's name, `<plugin>/<skill>` for one skill of a plugin that holds several tools,
`<plugin>@<marketplace>` when two marketplaces have it, or the path of a plugin folder.

  plugin-tuneup show <target>        what it is made of, whether its versions agree, what ties it to one person or machine
  plugin-tuneup evidence <target>    how it did in real sessions: uses and failures per version, failures grouped
  plugin-tuneup around <file> <time>  read a session around a moment that evidence printed
  plugin-tuneup begin <target>       start a run, or go on with an open one: what earlier runs shipped, left open, settled
  plugin-tuneup add <target> <kind> "<title>" [--evidence E]      record a finding; refuses one that is known already
  plugin-tuneup set <target> <id>... <status> [--why W] [--evidence E] [--version V] [--pr URL]
  plugin-tuneup measure <target> "<name>" <value> --how "<how it was counted>"
  plugin-tuneup finish <target>      close the run
  plugin-tuneup status [<target>]    every plugin that had a run, or everything recorded about one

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
SETTLED = ("dropped", "refuted")
SWEEPS = ("bugs", "features")   # a run that looks for one thing
FIRST_WINDOW = 14   # days of sessions a first run looks at


class Fail(Exception):
    pass


def config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def state_dir():
    return Path(os.environ.get("PLUGIN_TUNEUP_HOME")
                or Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "plugin-tuneup")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
        whole, _, self.part = text.partition("/")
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
            self.key = f"{self.name}/{self.part}"
            if self.part not in self.skills():
                raise Fail(f"{whole} has no skill {self.part}; it has {', '.join(self.skills()) or 'none'}")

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
    return bool({"test", "tests", "__tests__"} & set(rel.parts[:-1])) or re.search(r"(^test_|_test\.|\.test\.)", rel.name)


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
    looks = [("this person", re.compile("|".join(map(re.escape, sorted(me))) or r"(?!)", re.I)),
             ("a private path or address", re.compile(
                 r"/(?:Users|home)/[a-z][\w.-]+|(?<![\w/])~/[\w.][\w./-]*|\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}\b")),
             ("another plugin", re.compile(
                 r"(?<![\w/-])(?:" + "|".join(map(re.escape, sorted(others, key=len, reverse=True))) + r"):[a-z][\w-]+"
                 if others else r"(?!)")),
             ("another plugin's command", re.compile(
                 r"(?<![\w/.-])(?:" + "|".join(map(re.escape, sorted(commands, key=len, reverse=True))) + r")(?= [a-z<-])"
                 if commands else r"(?!)")),
             ("a program", re.compile(r"(?:(?<=^)|(?<=[`\"'(|;&]))\s*(" + "|".join(TOOLS) + r")(?=[ \"'`]\S*)", re.M)),
             ("an environment variable", re.compile(r"(?:environ(?:\.get)?[\[(]\s*[\"']|process\.env\.|\$\{?)([A-Z][A-Z0-9_]{3,})"))]
    out = defaultdict(lambda: defaultdict(list))
    for path in target.files():
        rel = path.relative_to(target.root)
        if path.suffix not in TEXT or is_test(rel) or path.name in ("LICENSE", "plugin.json", "package.json"):
            continue
        for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            for what, pattern in looks:
                for m in pattern.finditer(line):
                    out[what][m[m.lastindex or 0].strip()].append(f"{rel}:{n}")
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

NOT_TYPED = re.compile(r"\s*(<|Caveat:|Another Claude session|\[Request interrupted|\[SYSTEM NOTIF|Base directory for this|This session is being)")


def patterns(target):
    """(regex of a shell command that runs the target, regex of a path that names its version)"""
    name, part = re.escape(target.name), target.part
    starts = r"(?:^|[;&|(]|\b(?:then|do|else|time|timeout \S+)\s)\s*(?:\w+=\S*\s+)*"
    script = rf"(?:python3?|sh|bash|node|uv run(?: --script)?)\s+[\"']?\S*/{name}/\d[^/\s]*/" + (rf"skills/{re.escape(part)}/" if part else "")
    commands = [] if part else target.commands()
    ran = "|".join([*(re.escape(c) + r"(?=\s|$)" for c in commands), script])
    return re.compile(f"{starts}(?P<ran>{ran})", re.M), re.compile(rf"/{name}/(\d[\w.+-]*)/")


def installs(target):
    """[(time, version)] of the versions in the plugin cache, oldest first"""
    return sorted((datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"), p.name)
                  for p in (target.root.parent if target.repo is not None else target.root).glob("[0-9]*") if p.is_dir())


def hook_marks(target):
    """(names of the scripts its hooks run, fixed texts those print). A transcript numbers the hook that blocked a call
    but does not name it, so the text is what tells whose it was."""
    declared = json.dumps(read_json(target.root / "hooks/hooks.json"))
    named = {w for w in re.findall(r"[\w.-]+", declared.replace("CLAUDE_PLUGIN_ROOT", "")) if len(w) > 3}
    scripts = {} if target.part else {p.name: p for p in target.files() if p.name in named and p.suffix in (".py", ".sh", ".js", ".mjs", "")}
    if scripts and set(scripts) <= set(target.commands()):   # a bare shim: the code behind it is what speaks
        scripts |= {p.name: p for p in target.files() if p.suffix in (".py", ".js", ".mjs") and not is_test(p.relative_to(target.root))}
    texts = {f"{target.name}: "} if scripts else set()
    for path in scripts.values():
        texts |= {m.strip() for m in re.findall(r"[^\"'`{}\\\n]{30,}", path.read_text(errors="replace")) if " " in m.strip()}
    return sorted(scripts), sorted(texts)


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text") or "" for b in content or [] if isinstance(b, dict))


HOOK_ERROR = re.compile(r"(\w+(?::\w+)?) hook error: \[[^\]]*\]:?\s*")


def unwrap(said):
    """The words in a hook's output: plain text, a list of texts, or its JSON answer."""
    if isinstance(said, str) and said.startswith("{"):
        with contextlib.suppress(ValueError):
            said = json.loads(said)
    if isinstance(said, dict):
        said = said.get("blockingError") or said.get("reason") or said.get("systemMessage") or said.get("hookSpecificOutput") or said
    if isinstance(said, dict):
        said = said.get("additionalContext") or said.get("permissionDecisionReason") or json.dumps(said)
    return " ".join(said) if isinstance(said, list) else str(said)


def scan(job):
    """What one transcript file says about the target: (calls {id: call}, prompts {id: (time, text)},
    hooks {id: (time, version, what it did, text)}, tuning it now?)"""
    path, since, name, part, ran, versioned, commands, installed, marks = job
    needles = [w.encode() for w in {name, *commands}]
    data = Path(path).read_bytes()
    scripts, texts = marks
    calls, prompts, hooks, tuning, version = {}, {}, {}, False, None
    if not any(w in data for w in needles) and not (texts and b"hook" in data):
        return path, calls, prompts, hooks, tuning
    wanted = f"{name}:{part}" if part else f"{name}:"
    if began := re.search(rb'"timestamp":\s*"([^"]+)', data):   # a session keeps the version it started with
        version = next((v + "?" for at, v in reversed(installed) if at < began[1].decode()), "?")
    for line in data.splitlines():
        if b"tool_result" not in line and b'"hook_' not in line and not any(w in line for w in needles):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        kind, when = row.get("type"), row.get("timestamp") or ""
        if kind not in ("user", "assistant", "attachment"):
            continue
        if b"plugins/cache" in line and (seen := versioned.search(line.decode(errors="replace"))):
            version = seen[1]
        if when < since:
            continue
        if kind == "attachment":
            hook = row.get("attachment") or {}
            said = hook.get("blockingError") or hook.get("content") or hook.get("stdout") or hook.get("stderr")
            if not said or not str(hook.get("type")).startswith("hook_"):
                continue
            said = unwrap(said)
            if any(x in str(hook.get("command")) for x in scripts) or any(x in said for x in texts):
                did = "blocked" if "blocking" in hook["type"] else "failed" if hook.get("exitCode") else "said"
                hooks[hook.get("toolUseID") or row.get("uuid")] = (when, version, f"{hook.get('hookName') or hook.get('hookEvent')} {did}", said)
            continue
        content = (row.get("message") or {}).get("content")
        if kind == "user" and not row.get("isMeta") and not row.get("isSidechain"):
            said = text_of(content)
            if said and any(w.decode() in said for w in needles) and not NOT_TYPED.match(said):
                prompts[row.get("uuid")] = (when, " ".join(said.split()))
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                given = block.get("input") or {}
                command = str(given.get("command") or "")
                skill = str(given.get("skill") or given.get("subagent_type") or "")
                tuning |= skill.startswith("plugin-tuneup") or bool(re.search(r"plugin-tuneup (begin|finish)\b", command))
                if skill.startswith(wanted) or skill == (part or name):
                    what = skill
                elif m := ran.search(command):
                    what = " ".join(command[m.start("ran"):].split("\n")[0].split())
                elif block.get("name", "").startswith(f"mcp__plugin_{name}_"):
                    what = block["name"]
                else:
                    continue
                calls[block["id"]] = {"when": when, "what": what, "version": version, "error": None}
            elif block.get("type") == "tool_result" and block.get("is_error"):
                error = text_of(block.get("content")) or "error"
                if block.get("tool_use_id") in calls:
                    calls[block["tool_use_id"]]["error"] = error
                if (m := HOOK_ERROR.match(error)) and any(x in error for x in texts):
                    hooks[block.get("tool_use_id")] = (when, version, f"{m[1]} blocked", error[m.end():])
    return path, calls, prompts, hooks, tuning


def short(what):
    """The command without its paths and values, so that equal uses count as one."""
    words = [w.rsplit("/", 1)[-1] if "/" in w else w for w in what.split()]
    if words[1:2] == ["-C"]:
        del words[1:3]
    return " ".join(words[:2])


def alike(text):
    """The text without the numbers and paths that differ each time."""
    return re.sub(r"\d+", "N", re.sub(r"(?<!\w)~?/[\w.~-]\S*|[\w.@-]+/[\w.@-]+/\S*", "<path>", " ".join(text.split())))


def reason(error, command):
    """The line of a failure that says what went wrong: the command's own, else the first that sounds like it."""
    lines = [x.strip() for x in error.splitlines() if x.strip()]
    code = lines.pop(0) + ": " if lines and lines[0].startswith("Exit code") else ""
    own = [x for x in lines if x.startswith(f"{command}:")]
    bad = [x for x in lines if re.search(r"(?i)error|fail|refus|denied|blocked|not |cannot|invalid|usage:", x)]
    return code + alike((own or bad or lines[-1:] or [""])[0])[:140]


def groups(rows, most):
    """Print {what: [(time, place)]}, the ones seen in most sessions first, each with its newest place."""
    def sessions(found):
        return len({place.split("/subagents/")[0].removesuffix(".jsonl") for _, place in found})
    for what, found in sorted(rows.items(), key=lambda r: (-sessions(r[1]), -len(r[1])))[:most]:
        print(f"  {len(found)}x in {sessions(found)} session(s) {what}\n      {max(found)[1]} {max(found)[0]}")
    if len(rows) > most:
        print(f"  {len(rows) - most} more kinds")


def evidence(target, since, excluded, projects):
    stamp = datetime.fromisoformat(since).timestamp()
    every = [p for p in projects.rglob("*.jsonl") if p.stat().st_mtime >= stamp]
    same = (since, target.name, target.part, *patterns(target), [] if target.part else target.commands(), installs(target), hook_marks(target))
    calls, prompts, hooks, left_out = {}, {}, {}, set()
    with ProcessPoolExecutor() as pool:
        for path, found, said, acted, tuning in pool.map(scan, [(str(p), *same) for p in every], chunksize=8):
            place = f"./{Path(path).relative_to(projects)}"   # folder names begin with a dash, like an option
            session = place.split("/subagents/")[0].rsplit("/", 1)[-1].removesuffix(".jsonl")
            if tuning or session in excluded:
                left_out.add(session)
            for all_of_them, here in ((calls, found), (prompts, said), (hooks, acted)):
                for ident, what in here.items():   # a continued session repeats the end of the one before it
                    all_of_them.setdefault(ident, (session, place, what))
    calls, prompts, hooks = ([x for x in d.values() if x[0] not in left_out] for d in (calls, prompts, hooks))
    print(f"transcripts: {projects}, {len(every)} files; a subagent counts as its session")
    print(f"{target.key} since {since}: {len(calls)} uses in {len({c[0] for c in calls})} sessions, "
          f"and its hooks acted {len(hooks)} times in {len({h[0] for h in hooks})}")
    if left_out:
        print(f"left out, as they worked on it or were excluded: {', '.join(sorted(left_out))}")
    per = defaultdict(lambda: [0, 0, 0, set()])
    for session, _, c in calls:
        per[c["version"]][0] += 1
        per[c["version"]][1] += bool(c["error"])
        per[c["version"]][3].add(session)
    for session, _, h in hooks:
        per[h[1]][2] += 1
        per[h[1]][3].add(session)
    print("\nversion loaded: uses, failures, hook actions, sessions   (1.2? = taken from what was installed when the session began)")
    for version, (uses, failures, acts, sessions) in sorted(per.items(), key=lambda v: [int(x) for x in re.findall(r"\d+", v[0])]):
        print(f"  {version}: {uses}, {failures}, {acts}, {len(sessions)}")
    if calls:
        print("\nuses: " + ", ".join(f"{what} {n}" for what, n in Counter(short(c["what"]) for _, _, c in calls).most_common(15)))
    failed, acted = defaultdict(list), defaultdict(list)
    for _, place, c in calls:
        if c["error"]:
            failed[f"{short(c['what'])}: {reason(c['error'], c['what'].split()[0])}"].append((c["when"], place))
    for _, place, (when, _, did, text) in hooks:
        acted[f"{did}: {alike(text)[:140]}"].append((when, place))
    if failed:
        print("\nfailures (a non-zero exit can be a normal answer), with the newest one:")
        groups(failed, 25)
    if acted:
        print("\nwhat its hooks did (one that stayed silent leaves no trace), with the newest one:")
        groups(acted, 20)
    print(f"\nwhat the user typed that names it ({len(prompts)}, newest 20):")
    for (when, text), place in sorted((p, place) for _, place, p in prompts)[-20:]:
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
            start = since or (last["start"] if last else (datetime.now(timezone.utc) - timedelta(days=FIRST_WINDOW)).isoformat(timespec="seconds"))
            run = {"n": len(runs) + 1, "start": now(), "version": target.version(), "since": start, "measures": {},
                   "depth": depth or ("quick" if last else "full"), "only": only}
            runs.append(run)
            print(f"run {run['n']} of {target.key} at version {run['version']}, {kind_of(run)}")
        if last:
            print(f"last run: {last['start'][:10]}, version {last['version']} -> {last['end_version']}")
        print(f"sessions to look at: since {run['since']}")
    notes = folder(target.key) / f"run-{run['n']}"
    notes.mkdir(exist_ok=True)
    print(f"keep this run's notes and plan in {notes}")
    section("SHIPPED, NOT YET SEEN IN USE. Judge these first: works or failed?", [i for i in items if i["status"] == "shipped"])
    section("OPEN from before", [i for i in items if i["status"] in ("found", "confirmed", "approved", "later", "failed")])
    section("SETTLED. Do not bring these back without new evidence", [i for i in items if i["status"] in SETTLED])
    if last:
        print("\nLAST MEASURES. Count them the same way again:" + "".join(
            f"\n  {k}: {m['value']}  ({m['how']})" for k, m in last["measures"].items()) if last["measures"] else "\nThe last run measured nothing.")


def words(title):
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) > 2}


def add(target, kind, title, proof, new):
    with ledger(target.key) as data:
        run = open_run(data)
        mine = words(title)
        for item in data["items"]:
            theirs = words(item["title"])
            if not new and mine and len(mine & theirs) >= 0.6 * min(len(mine), len(theirs) or 1):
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
        if missing := [i for i in ids if i not in items]:
            raise Fail(f"no such item: {', '.join(missing)}")
        for item in (items[i] for i in ids):
            need = STATUSES[status]
            # What is said about a decision or a result belongs to that one, so an older text does not do.
            if need and not given.get(need) and not (status == "confirmed" and item.get(need)):
                raise Fail(f"{status} needs --{need}: " + {
                    "evidence": "where you saw it, a file:line, a command's output or a session",
                    "why": "the user's own words, or the reason", "version": "the version that has it"}[need])
            item.update({k: v for k, v in given.items() if v}, status=status, at=now())
            print(line(item))


def measure(target, name, value, how):
    with ledger(target.key) as data:
        run = open_run(data)
        before = next((r["measures"][name] for r in reversed(data["runs"][:-1]) if name in r["measures"]), None)
        run["measures"][name] = {"value": value, "how": how}
    print(f"{name}: {value}" + (f", before: {before['value']}" if before else ", the first time"))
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
        if undecided := [i for i in data["items"] if i["status"] == "confirmed"]:
            section("Still waiting for the user's decision:", undecided)
        if not run["measures"]:
            print("\nNothing was measured, so the next run cannot say whether it got better.")


def status(target):
    if target:
        with ledger(target.key, write=False) as data:
            if not data:
                raise Fail(f"{target.key} never had a run")
            for r in data["runs"]:
                measures = "".join(f"\n    {k}: {m['value']}  ({m['how']})" for k, m in r["measures"].items())
                print(f"run {r['n']} {kind_of(r)} {r['start'][:10]} {r['version']} -> {r.get('end_version', 'still open')}{measures}")
            for name in STATUSES:
                section(name.upper(), [i for i in data["items"] if i["status"] == name])
        return
    found = sorted(state_dir().glob("*/ledger.json"))
    for path in found:
        data = read_json(path)
        count = Counter(i["status"] for i in data["items"])
        run = data["runs"][-1]
        try:
            installed = Target(data["target"]).version()
        except Fail:
            installed = "not installed"
        print(f"{data['target']}: run {run['n']} {'closed' if run.get('end') else 'OPEN'} {run['start'][:10]} at "
              f"{run.get('end_version', run['version'])}, now {installed}; " + ", ".join(f"{n} {s}" for s, n in count.items()))
    if not found:
        print("no plugin had a run yet")


def when(text):
    """A date or time as the UTC time it names, in the form the transcripts use."""
    moment = datetime.fromisoformat(text)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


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
            c.add_argument("--since", type=when, help="a date or time; default: the start of the last run, else 14 days ago")
        if name == "evidence":
            c.add_argument("--exclude", action="append", default=[], metavar="SESSION")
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
            for option in ("why", "evidence", "version", "pr"):
                c.add_argument(f"--{option}")
        elif name == "measure":
            c.add_argument("name")
            c.add_argument("value")
            c.add_argument("--how", required=True)
    a = p.parse_args()
    if a.cmd == "around":
        around(a.projects / a.file, a.time, a.rows)
        return
    target = Target(a.target) if a.target else None
    if a.cmd == "show":
        show(target)
    elif a.cmd == "evidence":
        with ledger(target.key, write=False) as data:
            since = a.since or (data["runs"][-1]["since"] if data.get("runs") else
                                (datetime.now(timezone.utc) - timedelta(days=FIRST_WINDOW)).isoformat(timespec="seconds"))
        evidence(target, since, set(a.exclude), a.projects)
    elif a.cmd == "begin":
        begin(target, a.depth, a.since, a.only)
    elif a.cmd == "add":
        add(target, a.kind, a.title, a.evidence, a.new)
    elif a.cmd == "set":
        set_status(target, a.ids, a.status, {k: getattr(a, k) for k in ("why", "evidence", "version", "pr")})
    elif a.cmd == "measure":
        measure(target, a.name, a.value, a.how)
    elif a.cmd == "finish":
        finish(target)
    else:
        status(target)


if __name__ == "__main__":
    try:
        main()
    except Fail as e:
        sys.exit(f"plugin-tuneup: {e}")
    except BrokenPipeError:
        os._exit(0)
