"""The parts that are on: which ones there are, what is wrong with them, and one round of a part's program.

A part is a folder with a part.toml (TOML below) and up to two programs: its reader tells what a tracker or a chat
holds, its live check whether a merged change runs. Each gets one JSON object on standard input and prints one: the
calls to a connector that it needs first, its finished answer (FORMS), or an error in one line. Nothing it prints is
taken as it is: an entry without what it needs is left out and named, an optional field in another form is dropped, and
every text becomes one line."""
import json
import math
import os
import re
import signal
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import NamedTuple

import facts
import names
import ship
import table
from settings import Mistake, part_folders, toml_of

CONTRACT = 1
SECONDS = 60           # what one run of a program may take
KEEP = 1_000_000       # how many characters a part may keep until its next read
# The variables that a program of a part gets: what it needs to start, and to be signed in to GitHub as you are.
SEES = ("PATH", "HOME", "LANG", "GH_TOKEN", "GITHUB_TOKEN", "GH_CONFIG_DIR")
SPEAKS = {"read": "reader", "live": "live check"}   # a heading of part.toml: what its program is


class Part(NamedTuple):
    name: str
    folder: Path
    toml: dict       # what its part.toml holds
    settings: dict   # the user's own table for it


# part.toml: each heading with its lines, as {word: (what may stand there, in words, and as a check)}

def is_pattern(v):
    """Whether names.py can look for it: within a larger pattern, and it never fits an empty word."""
    try:
        return table.is_text(v) and bool(re.compile(v)) and not names.candidates("", [v])
    except re.error:
        return False


def is_calls(v):
    return isinstance(v, dict) and all(map(table.some_of(table.is_text), v.values()))


RUN = ('a program and its arguments, such as ["python3", "read.py"]', table.some_of(table.is_text))
TOML = {
    "": {
        "contract": (f"the number {CONTRACT}", lambda v: type(v) is int and v == CONTRACT),
        "about": ("one sentence that says what the part is", table.is_text),
        "read": ("lines below a heading [read]", lambda v: isinstance(v, dict)),
        "live": ("lines below a heading [live]", lambda v: isinstance(v, dict))},
    "read": {
        "run": RUN,
        "gives": ('one or more of "items", "signals" and "reviews"',
                  table.some_of(lambda v: v in ("items", "signals", "reviews"))),
        "calls": ('for each connector its tools that only read, such as {"Example Connector" = ["ListIssues"]}',
                  is_calls),
        "key": (r"a regular expression in '…' that fits the keys of its items, such as '[A-Z]+-\d+'. It has "
                "no flags at its start: write (?i:…) for (?i)…", is_pattern),
        "closes": ('a line with {key} in it, such as "Fixes {key}"', lambda v: table.is_text(v) and "{key}" in v)},
    "live": {"run": RUN},
}
NEEDED = {"": ("contract", "about"), "read": ("run", "gives"), "live": ("run",)}


def active(settings):
    """The parts that are on, but for those that `wrong` names."""
    return [part for part, faults in _on(settings) if not faults]


def giving(settings, what):
    """Those of them whose reader gives `items` or `reviews`."""
    return [part for part in active(settings) if what in part.toml.get("read", {}).get("gives", ())]


def wrong(settings):
    """A Mistake for each thing that keeps a part from running, and for each repo that leans on a part that is off or
    can't do what it is named for."""
    out = [Mistake(fault, None, lands=True) for _, faults in _on(settings) for fault in faults]
    on = {part.name: part for part in active(settings)}

    def why_not(word, name):
        """Why a line that names this part does nothing, or "" when it works."""
        if name not in settings.parts:
            return "is not on. Add it to `parts` under [on]"
        part = on.get(name)   # one with a fault is told above
        if part and word == "ask" and not (part.folder / "words/ask.md").exists():
            return "has no words/ask.md. Name one that has"
        if part and word == "live" and "live" not in part.toml:
            return "has no live check. Name one that has"
        return ""
    for file, tables in settings.tables:
        for repo, its in tables.items():
            named = {word: name for word in ("ask", "live") if table.is_part(name := its.get(word))}
            out += [Mistake(f"{file}, [repo.{table.toml(repo)}]: `{table.line(word, name)}` does nothing, because the "
                            f"part {name} {why}, or take this line out", (repo,))
                    for word, name in named.items() if (why := why_not(word, name))]
    return out


def mistakes(settings):
    """Everything that is wrong in the settings: in the two files, in a [repo.*] table, and with a part."""
    return [*settings.mistakes, *facts.mistakes(settings), *wrong(settings)]


def counts(settings):
    """A test for the name of a part: whether what it gave counts. That of a part that is off does not. While a mistake
    in the settings is about everything, or `parts` has a name that no part has, nobody can say which parts are off: so
    that of every part does."""
    unsure = any(mistake.repos is None for mistake in settings.mistakes) or not {*settings.parts} <= {*part_folders()}
    return lambda name: unsure or name in settings.parts


def _on(settings):
    """(the Part, [what is wrong with it]) for each that is on."""
    there = part_folders()
    for name in settings.parts:
        file, folder, toml, fault = f"parts/{name}/part.toml", there.get(name), None, ""
        if not folder:
            place = next(line[0] for line in reversed(settings.lines) if line[1:3] == ("[on]", "parts"))
            fault = f"{place}, [on] parts: there is no part {name}, only {', '.join(there)}"
        elif not folder.exists():
            fault = f"parts/{name} can't be read: it is a link to {folder.resolve()}, which is not there"
        else:
            toml, fault = toml_of(file, folder / "part.toml")
            if toml is None and not fault:
                fault = f"{file} is not there: without it the part {name} is none"
        yield (Part(name, folder, toml, settings.part.get(name, {})), [fault] if fault else list(_faults(file, toml)))


def _faults(file, toml):
    """What is wrong with a part.toml."""
    if isinstance(toml.get("contract"), int) and toml["contract"] > CONTRACT:
        yield (f"{file}: `contract = {toml['contract']}` is written for a newer factory: update the software-factory "
               "plugin")
        return
    for heading, known in TOML.items():
        place, lines = f"{file}, [{heading}]" if heading else file, toml.get(heading) if heading else toml
        if not isinstance(lines, dict):   # it has no such program, or that is said already
            continue
        yield from (f"{place}: it has no `{word}`" for word in NEEDED[heading] if word not in lines)
        for word, value in lines.items():
            if word not in known:
                yield f"{place}: there is no `{word}`, only {', '.join(known)}"
            elif not known[word][1](value):
                yield f"{place}: `{table.line(word, value)}` does not count. It takes {known[word][0]}"
        if heading == "read" and "items" in (lines.get("gives") or ()) and "key" not in lines:
            yield f"{place}: it gives items, so it needs a `key`: {known['key'][0]}"


# What a program may say. Each function gives the value as it is used, or None when it has another form.

STATES = ("open", "started", "landed", "done", "dropped")


def text(v):
    return " ".join(v.split()) or None if isinstance(v, str) else None


def word(v):
    return v if isinstance(v, str) and re.fullmatch(r"\S+", v) else None


def one_of(*these):
    return lambda v: v if v in these else None


def yes_or_no(v):
    return v if isinstance(v, bool) else None


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def link(v):
    return v if isinstance(v, str) and re.fullmatch(r"https?://\S+", v) else None


def pull(v):
    return v if isinstance(v, str) and names.PULL.fullmatch(v) else None


def list_of(ok):
    """A list with one wrong entry is wrong."""
    return lambda v: v if isinstance(v, list) and all(ok(one) is not None for one in v) else None


def repo(v):
    return v if table.is_repo(v) and "*" not in v else None


def day(v):
    try:
        return v if isinstance(v, str) and date.fromisoformat(v).isoformat() == v else None
    except ValueError:
        return None


def person(v):
    """Whether somebody is trusted is never guessed."""
    if not isinstance(v, dict) or text(v.get("name")) is None or yes_or_no(v.get("trusted")) is None:
        return None
    return {"name": text(v["name"]), "trusted": v["trusted"], **({"user": True} if v.get("user") is True else {})}


def group(v):
    if not isinstance(v, dict) or text(v.get("name")) is None:
        return None
    return {name: value for name, ok in (("name", text), ("ends", day), ("when", one_of("now", "next")))
            if (value := ok(v.get(name))) is not None}


def needs(v):
    """What can't be read holds the item up. Without it the item would look free to start."""
    if v is None:
        return None
    if not isinstance(v, list) or not all(isinstance(one, dict) and text(one.get("key")) for one in v):
        return [{"key": "its blockers could not be read", "state": "unknown"}]
    return [{"key": text(one["key"]), "state": one_of(*STATES)(one.get("state")) or "unknown",
             **({"sub": True} if one.get("sub") is True else {})} for one in v]


# {list: (the fields that an entry needs, those that it may have)}. The first field is what the entry is called.
FORMS = {
    "items": (
        {"key": word, "title": text, "url": link, "state": one_of(*STATES), "word": text, "by": person},
        {"repo": repo, "mine": yes_or_no, "marks": list_of(one_of("groomed", "picked", "asks")), "needs": needs,
         "prs": list_of(pull), "priority": one_of(1, 2, 3, 4), "due": day, "group": group, "repo_path": text}),
    "signals": (
        {"id": text, "kind": one_of("words", "asked")},
        {"prs": list_of(pull), "key": word, "by": person, "text": text, "url": link, "at": number,
         "about": lambda v: v}),
    "reviews": ({"pr": pull}, {"at": number, "about": lambda v: v}),
    "live": ({"pr": pull, "state": one_of("failed", "waiting", "unknown", "live", "none")}, {"say": text}),
}


def _entry(kind, given):
    """(what of an entry can be used, or None; why it can't be)."""
    needed, more = FORMS[kind]
    if not isinstance(given, dict):
        return None, f"it is {_shown(given)}"
    out = {}
    for name, ok in {**needed, **more}.items():
        if (value := ok(given.get(name))) is not None:
            out[name] = value
        elif name in needed:
            return None, f"its `{name}` is {_shown(given[name])}" if name in given else f"it has no `{name}`"
    if kind == "signals" and not (out.get("prs") or out.get("key")):
        return None, "it names neither `prs` nor a `key`"
    return out, ""


def _shown(value):
    return json.dumps(value, ensure_ascii=False)[:80]


# One round

def step(part, ask):
    """One round of a part's reader. `ask`: {"now", "me", "repos", "known", "prs", "keep", "answers"}. Gives {"calls"},
    the finished answer, or {"error"}.

    A finished answer has the lists that part.toml names under `gives`, `whole`, `said` and `keep`, and `left_out`:
    {key or id of an entry that can't be used: why}. Each item has the `closes` line of its part."""
    answer = _round(part, "read", ask)
    for item in answer.get("items", ()):
        item["closes"] = part.toml["read"].get("closes", "Closes {key}")
    return answer


def ask_live(part, merged, keep, now):
    """Asks a part's live check about the `merged` pull requests. Gives {"calls"}, {"error"}, or the finished answer:
    {"live": [{"pr", "state", "say"}], "keep", "said", "left_out"}, with "errors" when it could not read all of them."""
    return _round(part, "live", {"now": int(now), "merged": merged, "keep": keep, "answers": []})


def _round(part, what, ask):
    try:
        if what not in part.toml:
            raise ship.Fail(f"the part {part.name} has no {SPEAKS[what]}")
        said = _run(part, what, {"contract": CONTRACT, "settings": part.settings, **ask})
        partly = what == "live" and "live" in said   # only then it may name several
        errors = [said["error"]] if "error" in said else []
        if partly and errors and isinstance(said["error"], list):
            errors = said["error"]
        errors = [(text(one) or f"its {SPEAKS[what]} names an error without words")[:400] for one in errors]
        if errors and not partly:
            return {"error": errors[0]}
        if "calls" in said:
            if not (calls := [_call(part, one) for one in _list(said, "calls", what)]):
                raise ship.Fail(f"its {SPEAKS[what]} names no call and gives no answer either")
            return {"calls": calls}
        return {**_finished(part, what, said), **({"errors": errors} if errors else {})}
    except Exception as e:   # whatever a part gives, it stops no other
        why = str(e) if isinstance(e, ship.Fail) else f"its {SPEAKS[what]} could not be asked: {e!r}"
        return {"error": why[:400]}


def _run(part, what, ask):
    """The JSON object that a program answers."""
    program, *rest = part.toml[what]["run"]
    if program == "python3":
        program = sys.executable   # parts are promised 3.11 or newer, and this one is
    its = SPEAKS[what]
    try:
        ran = subprocess.Popen([program, *rest], cwd=part.folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, encoding="utf-8", errors="replace", start_new_session=True,
                               env={name: os.environ[name] for name in SEES if name in os.environ})
    except OSError as e:
        raise ship.Fail(f"its {its} does not start: {e}") from e
    with ran:
        try:
            # str: the user's settings for a part may hold a date.
            out, complaint = ran.communicate(json.dumps(ask, default=str), timeout=SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(ran.pid, signal.SIGKILL)   # with all that it started, such as the Python below a `uv run`
            raise ship.Fail(f"its {its} did not end within {SECONDS} seconds") from None
    if ran.returncode:
        last = (complaint.strip().splitlines() or ["it does not say why"])[-1]
        raise ship.Fail(f"its {its} broke off with exit code {ran.returncode}: {last}")
    try:
        said = json.loads(out)
    except ValueError:
        said = None
    if not isinstance(said, dict):
        raise ship.Fail(f"its {its} did not print one JSON object, but {_shown(out.strip())}")
    return said


def _list(said, name, what):
    if not isinstance(said.get(name), list):
        raise ship.Fail(f"the answer of its {SPEAKS[what]} has no list `{name}`")
    return said[name]


def _call(part, one):
    """A call that a program asks for. It may only use the tools that part.toml names."""
    if not (isinstance(one, dict) and isinstance(server := one.get("server"), str)
            and isinstance(args := one.get("args", {}), dict)):
        raise ship.Fail(f"it asks for a call that can't be read: {_shown(one)}")
    tool = one.get("tool")
    if tool not in part.toml.get("read", {}).get("calls", {}).get(server, ()):
        raise ship.Fail(f"it asks for the tool {tool} of {server}, which its part.toml does not name under `calls`: "
                        "refused")
    return {"server": server, "tool": tool, "args": args}


def _finished(part, what, said):
    out, left_out = {}, {}
    for kind in part.toml[what]["gives"] if what == "read" else ("live",):
        out[kind] = []
        for n, given in enumerate(_list(said, kind, what), 1):
            entry, why = _entry(kind, given)
            if entry:
                out[kind].append(entry)
            else:
                called = given.get(next(iter(FORMS[kind][0]))) if isinstance(given, dict) else None
                left_out[text(called) or f"number {n} of its {kind}"] = why
    if what == "read":
        if yes_or_no(said.get("whole")) is None:
            raise ship.Fail("the answer of its reader does not say whether it is `whole`")
        out["whole"] = said["whole"]
    keep = said.get("keep", {})
    if not isinstance(keep, dict) or len(json.dumps(keep)) > KEEP:
        raise ship.Fail(f"what its {SPEAKS[what]} wants to keep is no object, or larger than 1 MB")
    return {**out, "keep": keep, "said": (text(said.get("said")) or "")[:300], "left_out": left_out}
