"""The part `ticket-files`, run as the core runs it, on five small repos that keep their tickets in five ways. A program
beside it plays `gh`: it answers the reader's questions from `hub.repos`, in the form in which GitHub gave its answers
on 2026-12-25."""
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

PART = Path(__file__).resolve().parent.parent / "parts" / "ticket-files"
TOML = tomllib.loads((PART / "part.toml").read_text())
GH = """#!{python}
import hashlib, json, re, sys
from pathlib import Path
here, query = Path(__file__).parent, json.loads(sys.stdin.read())["query"]
hub = json.loads((here / "hub.json").read_text())
with open(here / "asked.jsonl", "a") as f: f.write(json.dumps(query) + "\\n")
if hub["says"] is not None:
    sys.stdout.write(hub["says"][0]); sys.stderr.write(hub["says"][1]); sys.exit(1)

def oid(text): return hashlib.sha1(text.encode()).hexdigest()

def node(files, path, depth):
    if path in files: return {"oid": oid(files[path])}
    below = [at[len(path):].lstrip("/").split("/")[0] for at in files if at.startswith(f"{path}/")]
    if not below: return None
    names = {name: node(files, f"{path}/{name}", depth - 1) for name in below} if depth else {}
    return {"oid": oid(path), "entries": [
        {"name": name, "oid": its["oid"], **({"object": {"entries": its.get("entries", [])}} if depth > 1 else {})}
        for name, its in names.items()]}

data, errors = {}, []
for part in re.split(r"(?=\\br\\d+:repository)", query)[1:]:
    alias, repo = re.match(r"(r\\d+)", part)[1], "/".join(re.findall(r'(?:owner|name):"(.*?)"', part)[:2])
    if repo not in hub["repos"]:
        data[alias] = None
        errors.append({"path": [alias], "message": f"Could not resolve to a Repository with the name '{repo}'."})
        continue
    files, its = hub["repos"][repo], {"nameWithOwner": repo}
    for ask in re.split(r"(?=\\b[fbp]\\d+:)", part)[1:]:
        name = ask.partition(":")[0]
        if name[0] == "f": its[name] = node(files, re.search(r'"HEAD:(.*?)"', ask)[1], ask.count("entries"))
        if name[0] == "b":
            text = next(text for text in files.values() if oid(text) in ask)
            its[name] = {"text": text[:9000], "isTruncated": len(text) > 9000}
        if name[0] == "p": its[name] = hub["pulls"].get(f"https://github.com/{repo}/pull/{name[1:]}")
    data[alias] = its
print(json.dumps({"data": data, "errors": errors}))
sys.exit(bool(errors))
"""
# The five ways: fields at the top of each file, a line under its title, a folder for each round, and two lists.
FRONT = """---
id: EX-{n}
title: "Say hello: {n} times"
status: {status}
depends_on: [{needs}]
{more}---

# EX-{n} — Say hello

## Acceptance criteria
- [ ] it says hello
"""
UNDER = """# {key} — Upgrade the kernel (later)

- **Status:** {status}
- **Blast radius:** low
- **Depends on:** {needs}

## Objective
Status: not this one.
"""
ROUND = """# {key} Tool Registry

Rank: `R0`

## Summary
Say hello.

## Dependencies
{needs}

## Notes
Depends on: nothing here
"""
PLAN = """# Plan
Each box is a ticket. `[ ]` is open.

## P1 · Logs

- [x] **OX-1a** (#7) Bind the ids. Test it.
- [x] **OX-1b** Emit the wait.
- [x] **OX-2a** Log it.
- [ ] **OX-2b** (#20, needs 1a–b and 2a) Count each slot once in `v1.2`. Label the
      estimates.
- [ ] **OX-2c** (needs 1–2b) Update the README.

## P3 · Later

- [ ] **OX-3a** *Deferred.* Read them in one query. Wait until it is out.

## Sign-off

- [ ] **OX-4a** Run it all.
"""
REVIEW = """# Review
- [x] **B1** Fix the port.
- [~] **B2** **The page breaks its own rules.** Two of three are done.
- [n] **B3** *(declined: too much churn.)* Ship an example.
- [?] **B4** Protection is off by default.
- [ ] **C1** The script pins one name. → **E1**
- [ ] **C2** Weak tests. → related to **E1**
- [ ] **D1** Build the image. Fix **B1** first.
- [ ] **E1** Widen the script. Closes **C1**.
"""


class Hub:
    def __init__(self, folder):
        self.folder, self.pulls, self.says, self.keep = folder, {}, None, {}
        self.repos = {
            "octocat/front": {
                "docs/tickets/EX-1-hello.md": FRONT.format(n=1, status="done", needs="", more=""),
                "docs/tickets/EX-2-hello.md": FRONT.format(n=2, status="todo", needs="EX-1, EX-3", more=""),
                "docs/tickets/EX-3-hello.md": FRONT.format(n=3, status="in-review", needs="",
                                                           more="superseded_by: EX-2\n"),
                "docs/README.md": "no ticket"},
            "octocat/under": {
                "up/tasks/T00-TEMPLATE.md": UNDER.format(key="T00", status="☐ todo", needs="<ids, or —>"),
                "up/tasks/T01-pin.md": UNDER.format(key="T01", status="✔ done (2026-06-20)", needs="—"),
                "up/tasks/T20-kernel.md": UNDER.format(key="T20", status="⏸ deferred (gated)",
                                                       needs="T01 (all nodes) + all gates below")},
            "mona/rounds": {
                "tickets/INDEX.md": "no ticket",
                "tickets/R0/R0-001_registry.md": ROUND.format(key="R0-001", needs="- None"),
                "tickets/R1/R1-002_registry.md": ROUND.format(key="R1-002", needs="- `R0-001`\n- Store support")},
            "octocat/plan": {"docs/plan.md": PLAN},
            "mona/review": {"review.md": REVIEW}}
        self.lists = {"octocat/front": ["docs/tickets"], "octocat/under": ["up/tasks/T*-[a-z]*.md"],
                      "mona/rounds": ["tickets/R*"], "octocat/plan": ["docs/plan.md"], "mona/review": ["review.md"]}

    def one(self, text, path="docs/tickets/EX-1-hello.md", listed="docs/tickets"):
        """Only the repo octocat/hello, with this one file."""
        self.repos, self.lists = {"octocat/hello": {path: text}}, {"octocat/hello": [listed]}
        return self

    def ask(self, **over):
        return {"contract": 1, "now": 1798127000, "settings": self.lists, "me": {"github": "octocat"}, "repos": [],
                "known": [], "prs": [*self.pulls], "keep": self.keep, "answers": [], **over}

    def read(self, **over):
        """What the reader says; what it keeps is there at the next read."""
        (self.folder / "hub.json").write_text(json.dumps({"repos": self.repos, "pulls": self.pulls, "says": self.says}))
        (self.folder / "asked.jsonl").write_text("")
        done = subprocess.run([sys.executable, *TOML["read"]["run"][1:]], cwd=PART, input=json.dumps(self.ask(**over)),
                              text=True, capture_output=True, env={"PATH": str(self.folder)}, timeout=30)
        assert (done.returncode, done.stderr) == (0, "")
        out = json.loads(done.stdout)
        self.keep = out.get("keep", self.keep)
        return out

    def items(self, **over):
        return {i["key"]: i for i in self.read(**over)["items"]}

    def asked(self):
        """The questions of the last read."""
        return [json.loads(line) for line in (self.folder / "asked.jsonl").read_text().splitlines()]

    def pull(self, n, repo="octocat/hello", title="t", branch="b"):
        url = f"https://github.com/{repo}/pull/{n}"
        self.pulls[url] = {"url": url, "title": title, "headRefName": branch}
        return url


@pytest.fixture
def hub(tmp_path):
    gh = tmp_path / "gh"
    gh.write_text(GH.replace("{python}", sys.executable))
    gh.chmod(0o755)
    return Hub(tmp_path)


def needs(item):
    return {need["key"].partition("#")[2] or need["key"]: need["state"] for need in item["needs"]}


# The five ways to keep tickets

def test_what_is_not_over_is_listed_from_all_five(hub):
    out = hub.read()
    assert {i["key"]: i["state"] for i in out["items"]} == {
        "front#EX-2": "open", "under#T20": "open", "rounds#R0-001": NO_STATUS, "rounds#R1-002": NO_STATUS,
        "plan#OX-2b": "open", "plan#OX-2c": "open", "plan#OX-3a": "open", "plan#OX-4a": "open",
        "review#B2": "started", "review#B4": "open", "review#C1": "open", "review#C2": "open", "review#D1": "open",
        "review#E1": "open"}
    assert (out["whole"], out["said"]) == (True, "22 tickets in 9 files")


NO_STATUS = "no status: write `Status: todo` under its title"


def test_the_core_takes_them_and_names_those_without_a_status(hub, load, monkeypatch):
    hub.read()
    monkeypatch.setenv("PATH", str(hub.folder))
    out = load("parts").step(load("parts").Part("ticket-files", PART, TOML, hub.lists), hub.ask())
    assert (len(out["items"]), out["items"][0]["closes"]) == (12, "Closes {key}")
    assert out["left_out"] == dict.fromkeys(["rounds#R0-001", "rounds#R1-002"], f'its `state` is "{NO_STATUS}"')


def test_fields_at_the_top_of_a_file(hub):
    assert hub.items()["front#EX-2"] == {
        "key": "front#EX-2", "title": "Say hello: 2 times", "state": "open", "word": "todo", "repo": "octocat/front",
        "repo_path": "docs/tickets/EX-2-hello.md", "mine": True, "by": {"name": "octocat/front", "trusted": True},
        "url": "https://github.com/octocat/front/blob/HEAD/docs/tickets/EX-2-hello.md", "prs": [],
        "needs": [{"key": "front#EX-1", "state": "done"}, {"key": "front#EX-3", "state": "dropped"}]}


def test_lines_under_the_title_and_a_blocker_in_words(hub):
    item = hub.items()["under#T20"]
    assert (item["title"], item["word"]) == ("Upgrade the kernel (later)", "deferred")
    assert needs(item) == {"T01": "done", "all gates below": "unknown", "deferred": "unknown"}


def test_a_section_that_names_what_comes_first(hub):
    item = hub.items()["rounds#R1-002"]
    assert (item["title"], item["repo_path"]) == ("Tool Registry", "tickets/R1/R1-002_registry.md")
    assert list(needs(item)) == ["R0-001", "Store support"]


def test_a_box_in_a_list(hub):
    item = hub.items()["plan#OX-2b"]
    assert (item["title"], item["word"], item["priority"]) == ("Count each slot once in `v1.2`", "open", 2)
    assert item["url"] == "https://github.com/octocat/plan/blob/HEAD/docs/plan.md?plain=1#L9"


@pytest.mark.parametrize("key, blockers", [
    ("plan#OX-2b", {"OX-1a": "done", "OX-1b": "done", "OX-2a": "done"}),
    ("plan#OX-2c", {"OX-1a": "done", "OX-1b": "done", "OX-2a": "done", "OX-2b": "open"}),
    ("plan#OX-3a", {"deferred": "unknown"}), ("plan#OX-4a", {}),
    ("review#C1", {"E1": "open"}), ("review#C2", {}), ("review#D1", {"B1": "done"})])
def test_what_comes_before_a_box(hub, key, blockers):
    assert needs(hub.items()[key]) == blockers


@pytest.mark.parametrize("key, state, word, marks", [
    ("B1", "done", "done", None), ("B2", "started", "partly done", None), ("B3", "dropped", "declined", None),
    ("B4", "open", "needs a decision", ["asks"]), ("E1", "open", "open", None)])
def test_the_marks_in_a_box(hub, key, state, word, marks):
    item = hub.items(known=[f"review#{key}"])[f"review#{key}"]
    assert (item["state"], item["word"], item.get("marks")) == (state, word, marks)


# What a ticket's own file may say

@pytest.mark.parametrize("line, state, word", [
    ("status: todo   # or done", "open", "todo"), ("status: in-progress", "started", "in-progress"),
    ("status: In Progress", "started", "in-progress"), ("status: in-review", "landed", "in-review"),
    ("status: done", "done", "done"), ("status: blocked", "open", "blocked"), ("status: wontfix", "wontfix", "wontfix"),
    ("status:", NO_STATUS, "none"), ("status: done but not tried", "done-but-not-tried", "done-but-not-tried")])
def test_a_status_it_does_not_know_is_passed_on_and_never_guessed(hub, line, state, word):
    item = hub.one(f"---\n{line}\n---\n# EX-1 Hello\n").items(known=["hello#EX-1"])["hello#EX-1"]
    assert (item["state"], item["word"]) == (state, word)


def test_one_in_review_has_landed_and_waits_for_the_users_own_test(hub):
    item = hub.one("Status: in-review\n").items()["hello#EX-1"]
    assert (item["state"], item["marks"]) == ("landed", ["asks"])


@pytest.mark.parametrize("field, blockers", [
    ("depends_on: []", []), ("depends_on: none", []), ("depends_on: —", []), ("depends_on: EX-8", ["EX-8"]),
    ("depends_on:\n  - EX-8\n  - EX-9", ["EX-8", "EX-9"]),
    ("depends_on: EX-8 and the new disk", ["EX-8", "the new disk"])])
def test_the_ways_to_write_what_comes_first(hub, field, blockers):
    item = hub.one(f"---\nstatus: todo\n{field}\n---\n").items()["hello#EX-1"]
    assert item["needs"] == [{"key": key, "state": "unknown"} for key in blockers], "EX-8 is no ticket there"


def test_a_ticket_that_another_one_replaced_is_dropped(hub):
    item = hub.items(known=["front#EX-3"])["front#EX-3"]
    assert (item["state"], item["word"]) == ("dropped", "replaced by EX-2")


# What a ticket is called

def test_its_key_stays_when_its_text_changes(hub):
    before = [*hub.one("# EX-1 Hello\nStatus: todo\n").items()]
    assert before == [*hub.one("# Another title\nStatus: in progress\n").items()] == ["hello#EX-1"]


def test_the_owner_stands_before_it_where_two_repos_share_a_name(hub):
    hub.one("Status: todo\n")
    hub.repos["mona/hello"], hub.lists["mona/hello"] = hub.repos["octocat/hello"], ["docs/tickets"]
    assert [*hub.items()] == ["octocat/hello#EX-1", "mona/hello#EX-1"]


def test_a_file_without_a_key_in_its_name_goes_by_its_whole_name(hub):
    assert [*hub.one("Status: todo\n", "docs/tickets/fix-2-doors.md").items()] == ["hello#fix-2-doors"]


def test_a_number_in_front_would_look_like_a_pull_request_so_it_is_not_taken(hub):
    item = hub.one("Status: todo\n", "docs/tickets/0007-doors.md").items()["hello#0007-doors"]
    assert item["state"] == "its file's name does not start with a letter, or has a space"


def test_two_tickets_of_one_name_are_both_left_out(hub):
    out = hub.one("- [ ] **EX-1** Say hello.\n- [x] **EX-1** Say bye.\n", "plan.md", "plan.md").read()
    assert [i["state"] for i in out["items"]] == ["two tickets have this name"] * 2


def test_a_box_without_a_name_is_told_unless_it_is_a_step_of_the_ticket_above(hub):
    text = "- [ ] **EX-1** Say hello.\n  - [ ] in German\n  - [ ] **EX-2** Say bye.\n- [ ] tidy\n"
    hub.one(text, "plan.md", "plan.md")
    assert {key: i["state"] for key, i in hub.items().items()} == {
        "hello#EX-1": "open", "hello#EX-2": "open", "hello#plan.md:4": "its box has no bold name"}


def test_the_core_knows_a_key_from_the_name_of_a_pull_request():
    said = ("hello#EX-12", "octocat/hello#R0-008", "hello#T20", "hello#OX-2b", "hello#7", "EX-12", "setup.md#install")
    assert [word for word in said if re.fullmatch(TOML["read"]["key"], word)] == [*said[:4]]


# Pull requests, and which repos count

@pytest.mark.parametrize("tied, where", [
    (True, {"branch": "feat/ex-1-hello"}), (True, {"title": "feat: say hello (EX-1)"}), (False, {"title": "like EX-1"}),
    (False, {"branch": "feat/ex-12"}), (False, {"branch": "feat/ex-1-hello", "repo": "mona/hello"})])
def test_an_open_pull_request_is_tied_by_its_branch_or_title(hub, tied, where):
    url = hub.one("Status: todo\n").pull(7, **where)
    assert hub.items()["hello#EX-1"]["prs"] == [url] * tied


def test_a_pull_request_that_github_shows_no_longer_ties_nothing(hub):
    hub.one("Status: todo\n")
    assert hub.items(prs=["https://github.com/octocat/hello/pull/7"])["hello#EX-1"]["prs"] == []


def test_a_repo_in_no_group_that_is_on_is_not_read(hub):
    out = hub.read(repos=["Octocat/*"])
    assert {i["repo"].partition("/")[0] for i in out["items"]} == {"octocat"}
    assert (out["whole"], out["said"]) == (True, "12 tickets in 6 files; mona/rounds is in no group that is on; "
                                                 "mona/review is in no group that is on")


def test_with_every_group_off_nothing_is_asked(hub):
    out = hub.read(repos=["lisa/*"])
    assert (out["items"], out["whole"], hub.asked()) == ([], True, [])


# Nothing is read twice

def test_two_calls_the_first_time_then_one_and_only_what_changed_is_read_again(hub):
    first = hub.read()
    assert [query.count("isTruncated") for query in hub.asked()] == [0, 9]
    assert hub.read() == first and [query.count("isTruncated") for query in hub.asked()] == [0]
    hub.repos["mona/review"]["review.md"] += "- [ ] **E2** New.\n"
    assert "review#E2" in hub.items() and [query.count("isTruncated") for query in hub.asked()] == [0, 1]


def test_a_new_version_of_the_reader_reads_all_of_it_again(hub):
    first = hub.read()
    hub.keep = {"by": "an older one", "files": {name: [oid, []] for name, (oid, _) in first["keep"]["files"].items()}}
    assert hub.read() == first


# What it can't read is told, and never looks like a finished list

@pytest.mark.parametrize("lists", [{}, {"folders": ["docs"]}, {"octocat/hello": "docs"}, {"octocat/hello": []},
                                   {"octocat/hello": {"folders": ["docs"]}}])
def test_without_a_list_in_the_settings_it_says_what_to_write(hub, lists):
    assert '"octocat/hello" = ["docs/tickets"] under [part.ticket-files]' in hub.read(settings=lists)["error"]


@pytest.mark.parametrize("says, told", [
    (["", "To get started with GitHub CLI, please run:\n  gh auth login"], "run:  gh auth login"),
    (['{"message": "Bad credentials"}', "gh: Bad credentials (HTTP 401)"], "gh: Bad credentials (HTTP 401)"),
    (['{"data": {"r0": {"renamed": 1}}}', ""], "a form that this version can't read")])
def test_an_answer_it_can_not_use_is_an_error(hub, says, told):
    hub.says = says
    out = hub.read()
    assert list(out) == ["error"] and " ".join(told.split()) in out["error"] and "\n" not in out["error"]


def test_without_gh_it_says_where_to_get_it(hub):
    (hub.folder / "gh").unlink()
    (hub.folder / "asked.jsonl").write_text("")
    assert "https://cli.github.com" in hub.read()["error"]


@pytest.mark.parametrize("lists, told", [
    ({"octocat/front": ["docs/old"]}, "octocat/front, docs/old: no ticket file is there. Mend the line"),
    ({"octocat/gone": ["docs"]}, "octocat/gone, docs: Could not resolve to a Repository with the name")])
def test_when_nothing_at_all_is_there_it_is_an_error(hub, lists, told):
    assert told in hub.read(settings=lists)["error"]


def test_a_list_too_long_for_github_to_give_whole_is_not_taken_for_all_of_it(hub):
    hub.one("- [ ] **EX-1** Say hello.\n" + "\nMore.\n" * 2000, "plan.md", "plan.md")
    assert [*hub.items()] == ["octocat/hello:plan.md"]


def test_one_place_that_is_missing_is_named_and_the_others_go_on(hub):
    hub.lists = {"octocat/front": ["docs/tickets", "docs/old"], "octocat/gone": ["docs"],
                 "octocat/plan": ["docs/plan.md"]}
    hub.repos["octocat/plan"]["docs/plan.md"] = "# All in the wiki now\n"
    out = hub.read()
    assert {i["key"]: i["state"] for i in out["items"]} == {
        "front#EX-2": "open", "octocat/front:docs/old": "no ticket file is there",
        "octocat/gone:docs": "Could not resolve to a Repository with the name 'octocat/gone'.",
        "octocat/plan:docs/plan.md": "no box is there"}
    assert not out["whole"]
