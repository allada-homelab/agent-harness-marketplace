"""The reader of the part `ticket-files`: tickets that are files in the user's repos, read with `gh` on each repo's
default branch. part.toml says which forms it knows.

A ticket is called `hello#EX-12`: its repo, as in the name of a pull request, then what the file's own name begins with,
or the bold name behind a box. Neither changes with the text. The owner stands before it only where two of these repos
share a name. `hello#7` is a pull request, so no ticket's name may start with a number.

What can't be read is never guessed: it goes out with the reason as its `state`, so that the core leaves it out and
tells the user, once.

The first call asks for the id of each file's text, and for the user's open pull requests in these repos; the second one
for the texts that are new. Each is one call for all repos. `keep` is {"by": ME, "files": {"octocat/hello:docs/plan.md":
[<the text's id>, <its rows>]}}."""
import hashlib
import json
import re
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import quote

ME = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()   # a new version may read the same text differently
PULL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
NAME = re.compile(r"[A-Z]+\d*-?\d+[a-z]?(?![A-Za-z\d])")   # EX-12, R0-008, T20 in front of a file's name
# Any other word goes out as it is. `in-review` stands on the default branch, so the change that wrote it has landed,
# and what is left is the user's own test.
STATES = {"todo": "open", "in-progress": "started", "in-review": "landed", "blocked": "open", "deferred": "open"}
BOXES = {" ": ("open", "open"), "x": ("done", "done"), "~": ("started", "partly done"),
         "?": ("open", "needs a decision"), "n": ("dropped", "declined")}
# An indented box without a bold name is a step of the ticket above it.
BOX = re.compile(r"^(?: *(?=[-*] \[.\] \*\*))?[-*] \[(.)\] (.*(?:\n(?! *[-*] \[| *\n|#).*)*)", re.M)
SETTING = '"octocat/hello" = ["docs/tickets"] under [part.ticket-files] in your settings'


class Stop(Exception):
    """The read can't go on; the text is one line for the user."""


# What a text says, as rows: {"id", "title", "word", "state", "waits": [what comes first, as it is written], …}

def named(value):
    """The single things in a field: "[EX-1, EX-2]", "EX-1 + EX-2 (why)", or a list with a line for each."""
    plain = re.sub(r"\([^()]*\)|[`\[\]*\"']", " ", value)
    found = (" ".join(one.split()).strip("-—. ") for one in re.split(r"[,;+\n]|\band\b", plain))
    return [one for one in found if re.search(r"\w", one) and one.lower() not in ("none", "null")]


def ticket(path, text):
    """The row of a file that is one ticket. Its fields stand between two lines `---`, under its title, or are
    sections."""
    top, body = re.match(r"(?:---\n(.*?)\n---\n)?(.*)", text, re.S).groups()
    under, *sections = re.split(r"^## ", body, flags=re.M)
    fields = {name.strip().lower().replace("_", " "): value for name, value in (
        *(section.partition("\n")[::2] for section in sections),
        *re.findall(r"^(?:[-*] )?\**([A-Za-z][\w ]*)\**:\**(.*(?:\n +.*)*)", under, re.M),
        *re.findall(r"^(\w+):(.*(?:\n[ -].*)*)", top or "", re.M))}
    stem = path.rpartition("/")[2].removesuffix(".md")
    name = (NAME.match(stem) or [stem])[0]
    title = fields.get("title") or (re.search(r"^# (.*)", under, re.M) or ["", name])[1]
    word = re.search(r"[a-z]+(?:[ -][a-z]+)*", fields.get("status", "").lower())
    word = word[0].replace(" ", "-") if word else ""
    row = {"id": name, "word": word or "none",
           "title": re.sub(rf"^{re.escape(name)}[\s:—–-]+", "", title.strip(" \"'")),
           "state": STATES.get(word, word) or "no status: write `Status: todo` under its title",
           "waits": named(fields.get("depends on") or fields.get("dependencies") or "")}
    if word == "in-review":
        row["marks"] = ["asks"]
    if other := named(fields.get("superseded by", "")):
        row |= {"word": f"replaced by {other[0]}", "state": "dropped"}
    if not re.fullmatch(r"[A-Za-z][\w.-]*", name):
        row["state"] = "its file's name does not start with a letter, or has a space"
    return row


def box(path, text, m):
    """The row of one box in a list."""
    line = text.count("\n", 0, m.start()) + 1
    if not (own := re.match(r"\*\*([A-Za-z][\w.-]*)\*\*(.*)", m[2], re.S)):
        return {"id": f"{path}:{line}", "line": line, "title": m[2], "word": "none", "waits": [],
                "state": "its box has no bold name"}
    said = " ".join(own[2].split())
    state, word = BOXES.get(m[1].lower(), (f"[{m[1]}]",) * 2)
    if state == "open" and (stop := re.match(r"\*(blocked|deferred)\.?\*", said, re.I)):
        word = stop[1].lower()
    needs = re.match(r"\([^()]*\bneeds ([^()]*)\)", said)
    text_of = re.sub(r"^((\*[^*]+\*|\([^()]*\)) *)+", "", said).replace("**", "")
    row = {"id": own[1], "line": line, "word": word, "state": state,
           "title": re.split(r"\.(?: |$)", text_of)[0].strip() or own[1],
           "waits": [*named(needs[1] if needs else ""), *re.findall(r"→ \*\*([\w.-]+)\*\*", said),
                     *re.findall(r"\*\*([\w.-]+)\*\* first\b", said)]}
    if m[1] == "?":
        row["marks"] = ["asks"]
    heading = re.findall(r"^## (.*)", text[:m.start()], re.M)[-1:]
    if heading and (rank := re.match(r"P([0-3])\b", heading[0])):
        row["priority"] = int(rank[1]) + 1
    return row


def meant(said, own, ids):
    """The tickets that a blocker's words name, among `ids` in their order: "EX-9", or, on EX-41e, "41c", "40" for 40a
    to 40j, "39a–c" and "40–41d". None when they name none."""
    if said in ids:
        return [said]
    if not (m := re.fullmatch(r"((\d+)[a-z]?)(?:[–-](\d*)([a-z]?))?", said)):
        return None
    start = re.escape(re.sub(r"\d+[a-z]?$", "", own))
    first, last = ([n for n, one in enumerate(ids) if re.fullmatch(f"{start}{number}[a-z]?", one)]
                   for number in (m[1], m[1] if m[3] is None else (m[3] or m[2]) + m[4]))
    return ids[first[0]:last[-1] + 1] if first and last else None


# What GitHub says

def github(repos, asks):
    """What GitHub answers for each of `repos`, None for one that it does not show, and why it does not. `asks`: what to
    ask of each."""
    query = " ".join("r%d:repository(owner:%s,name:%s){nameWithOwner %s}" % (n, *map(json.dumps, repo.split("/")), ask)
                     for n, (repo, ask) in enumerate(zip(repos, asks, strict=True)) if ask)
    try:
        ran = subprocess.run(["gh", "api", "graphql", "--input", "-"], input=json.dumps({"query": f"{{{query}}}"}),
                             capture_output=True, encoding="utf-8", errors="replace", timeout=25)
    except subprocess.TimeoutExpired:
        raise Stop("GitHub did not answer within 25 seconds") from None
    except OSError:
        raise Stop("`gh` is not installed: see https://cli.github.com, then run `gh auth login`") from None
    try:   # not the exit code: gh also ends with 1 when GitHub refuses one repo and answers the rest
        answer = json.loads(ran.stdout)
        data = {int(name[1:]): its for name, its in answer["data"].items()}
    except (ValueError, LookupError, TypeError, AttributeError):
        raise Stop(f'GitHub could not be read, gh says "{" ".join((ran.stderr or ran.stdout).split())[:200]}". If you '
                   "are signed out, run `gh auth login`") from None
    return data, {int(e["path"][0][1:]): e["message"] for e in answer.get("errors", ()) if len(e.get("path", ())) == 1}


def split(path):
    """(the file or folder to ask for, the patterns for the names below it). A folder stands for its .md files."""
    names = [*path.strip("/").split("/"), *([] if path.endswith(".md") else ["*.md"])]
    at = next((n for n, name in enumerate(names) if "*" in name), len(names))
    return "/".join(names[:at]), names[at:]


def content(n, path):
    """The question for the id of a file, or for the names and ids below a folder, as deep as its patterns go."""
    base, patterns = split(path)
    below = ""
    for _ in patterns:
        deeper = f"object{{{below}}}" if below else ""
        below = f"... on Tree{{entries{{name oid {deeper}}}}}"
    return f"f{n}:object(expression:{json.dumps(f'HEAD:{base}')}){{oid {below}}}"


def files(node, patterns, at):
    """(path, id) of each file that the patterns fit."""
    if not patterns:
        return [(at, node["oid"])]
    return [found for entry in node.get("entries", ()) if fnmatchcase(entry["name"], patterns[0])
            for found in files({**(entry.get("object") or {}), "oid": entry["oid"]}, patterns[1:],
                               f"{at}/{entry['name']}".lstrip("/"))]


def ties(pr, name):
    """As the core ties a pull request to a whole key: by `(…)` in its title, or in its branch."""
    return f"({name})" in pr["title"] or bool(
        re.search(rf"(?<![a-z\d]){re.escape(name.lower())}(?![a-z\d])", pr["headRefName"].lower()))


# The answer

def item(repo, key, path, row):
    return {"key": key, "title": row["title"], "state": row["state"], "word": row["word"], "repo": repo,
            "repo_path": path, "mine": True, "url": f"https://github.com/{repo}/blob/HEAD/{quote(path)}"
            + (f"?plain=1#L{row['line']}" if "line" in row else ""),
            "by": {"name": repo, "trusted": True},   # part.toml says why
            **{name: row[name] for name in ("marks", "priority") if name in row}}


def items(repo, short, rows, prs):
    """The items of a repo. `rows`: (path, row) of each ticket there; `prs`: the user's open pull requests there."""
    ids = [row["id"] for _, row in rows]
    states = {row["id"]: row["state"] if ids.count(row["id"]) == 1 else "two tickets have this name" for _, row in rows}
    for path, row in rows:
        needs = [{"key": f"{short}#{one}", "state": states[one]} if one else {"key": said, "state": "unknown"}
                 for said in row["waits"] for one in meant(said, row["id"], ids) or [None]]
        if row["word"] in ("blocked", "deferred"):   # nothing but another word ends that
            needs.append({"key": row["word"], "state": "unknown"})
        yield {**item(repo, f"{short}#{row['id']}", path, {**row, "state": states[row["id"]]}), "needs": needs,
               "prs": [pr["url"] for pr in prs if ties(pr, row["id"])]}


def read(ask):
    lists = ask["settings"]
    if not lists or not all(
            repo.count("/") == 1 and isinstance(paths, list) and paths for repo, paths in lists.items()):
        raise Stop(f"say in which files your tickets are: write {SETTING}")
    repos = [repo for repo in lists if not ask["repos"]
             or any(fnmatchcase(repo.lower(), pattern.lower()) for pattern in ask["repos"])]
    pulls = [m.groups() for m in map(PULL.fullmatch, ask["prs"]) if m]
    seen, refused = github(repos, [" ".join([
        *(content(n, path) for n, path in enumerate(lists[repo])),
        *(f"p{pr}:pullRequest(number:{pr}){{url title headRefName}}"
          for its, pr in pulls if its.lower() == repo.lower())
    ]) for repo in repos]) if repos else ({}, {})

    there, missing = {}, []   # {(a repo's number, a path): (the text's id, whether it is a list)}
    for n, repo in enumerate(repos):
        for i, path in enumerate(lists[repo]):
            base, patterns = split(path)
            found = files(seen[n][f"f{i}"], patterns, base) if seen[n] and seen[n][f"f{i}"] else []
            there |= {(n, at): (oid, not patterns) for at, oid in found}
            if not found:
                missing.append((repo, path, "no ticket file is there" if seen[n] else refused.get(n, "it is hidden")))
    if repos and not there:
        raise Stop(f"{missing[0][0]}, {missing[0][1]}: {missing[0][2]}. Mend the line {SETTING}")

    called = {n: its["nameWithOwner"] for n, its in seen.items() if its}
    kept = ask["keep"]["files"] if ask["keep"].get("by") == ME else {}
    now = {at: kept.get(f"{called[at[0]]}:{at[1]}") for at in there}
    new = [at for at, was in now.items() if not was or was[0] != there[at][0]]
    if new:
        texts, _ = github(repos, [" ".join(
            f'b{i}:object(oid:"{there[at][0]}"){{... on Blob{{text isTruncated}}}}' for i, at in enumerate(new)
            if at[0] == n) for n in range(len(repos))])
        for i, at in enumerate(new):
            blob, (oid, is_list) = texts[at[0]][f"b{i}"], there[at]
            text = "" if blob["isTruncated"] else blob["text"]
            now[at] = [oid, [box(at[1], text, m) for m in BOX.finditer(text)] if is_list else [ticket(at[1], text)]]
    missing += [(called[n], path, "no box is there") for (n, path), (_, rows) in now.items() if not rows]

    shared = [repo.lower().partition("/")[2] for repo in lists]
    found = [one for n, repo in called.items() for one in items(
        repo, repo if shared.count(repo.lower().partition("/")[2]) > 1 else repo.partition("/")[2],
        [(at[1], row) for at, (_, rows) in now.items() if at[0] == n for row in rows],
        [pr for name, pr in seen[n].items() if name[0] == "p" and pr])]
    left = [one for one in found if one["state"] not in ("done", "dropped") or one["key"] in ask["known"]]
    lost = [item(repo, f"{repo}:{path}", path, {"title": path, "word": "none", "state": why})
            for repo, path, why in missing]
    off = "".join(f"; {repo} is in no group that is on" for repo in lists if repo not in repos)
    return {"items": [*left, *lost], "whole": not missing, "said": f"{len(found)} tickets in {len(now)} files{off}",
            "keep": {"by": ME, "files": {f"{called[n]}:{path}": was for (n, path), was in now.items()}}}


if __name__ == "__main__":
    try:
        out = read(json.load(sys.stdin))
    except Stop as e:
        out = {"error": str(e)}
    except (LookupError, TypeError, ValueError, AttributeError) as e:   # half a list would look like a quiet day
        out = {"error": f"GitHub's answer has a form that this version can't read ({e!r:.150}): update the plugin, or "
                        "report it"}
    print(json.dumps(out))
