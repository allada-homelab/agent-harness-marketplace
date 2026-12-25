"""The part `plane`, run as the core runs it, against a made-up Plane: a server that answers in the form of Plane's own
source (Community Edition 1.4.3 and 1.5.3), and refuses what that would refuse."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

PART = Path(__file__).resolve().parent.parent / "parts" / "plane"
TOML = tomllib.loads((PART / "part.toml").read_text())
WORDS = {p.stem: p.read_text() for p in (PART / "words").glob("*.md")}
READS, WRITES = "guests-example", "members-example"   # two made-up tokens
ASKS, PICKED = "Factory: needs input", "Factory: approach picked"
GROUPS = {"Backlog": "backlog", "Todo": "unstarted", "In Progress": "started", "Merged, not deployed": "started",
          "Done": "completed", "Cancelled": "cancelled"}
OCTO, MONA, GUEST = ({"id": f"id-{name}", "display_name": name} for name in ("octo", "mona", "factory"))


def project(name, **over):
    return {"id": f"id-{name}", "identifier": name, "is_member": True, "member_role": 5, "archived_at": None,
            "guest_view_all_features": True, **over}


def thing(key, word="Todo", labels=(), who=(OCTO,), blocked_by=(), parent=None, **over):
    """A work item of the user's that nothing is said about. `gone`: it is archived; `hidden`: its project is not the
    account's."""
    name, number = key.split("-")
    return {"id": f"id-{key}", "project": f"id-{name}", "sequence_id": int(number), "name": f"Title of {key}",
            "description_html": f"<p>Text of {key}</p>", "priority": "none", "target_date": None,
            "parent": parent and f"id-{parent}", "state": {"id": f"id-{word}", "name": word, "group": GROUPS[word]},
            "labels": [{"id": f"id-{label}", "name": label} for label in labels], "assignees": list(who),
            "created_by": OCTO, "blocked_by": list(blocked_by), "comments": [], **over}


class Plane:
    """`change(path, status, answer)` may give another status and answer; a text is sent as it is. `asked`: the method
    and path of each call. `ties`: the relations that were written."""

    def __init__(self, *things, projects=(project("EX"),), change=lambda path, status, answer: (status, answer)):
        self.things, self.projects, self.change = {one["id"]: one for one in things}, projects, change
        self.asked, self.ties, self.people = [], [], [OCTO, MONA, GUEST]
        plane = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = self.rfile.read(int(self.headers["Content-Length"] or 0))
                url = urlsplit(self.path)
                plane.asked.append(f"{self.command} {url.path}")
                query = {name: values[0] for name, values in parse_qs(url.query).items()}
                status, answer = plane.answer(self.command, url.path, query, json.loads(body or "null"),
                                              self.headers["X-API-Key"])
                status, answer = plane.change(url.path, status, answer)
                self.send_response(status)
                if status in (301, 302):
                    self.send_header("Location", answer)
                self.end_headers()
                self.wfile.write((answer if isinstance(answer, str) else json.dumps(answer)).encode())

            do_POST = do_PATCH = do_GET

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, method, path, query, body, token):
        if token not in (READS, WRITES):
            return 403, {"detail": "Given API token is not valid"}
        if not path.startswith("/api/v1/workspaces/example/"):
            return (403, {"detail": "no permission"}) if path.startswith("/api/v1/") else (200, "<!doctype html>")
        what = path.removeprefix("/api/v1/workspaces/example/").strip("/").split("/")
        if method != "GET" and token == READS and what[4:5] != ["comments"]:
            return 403, {"detail": "You do not have permission to perform this action."}
        match what:
            case ["projects"]:
                return 200, self.page(self.projects, query)
            case ["work-items", "search"]:
                return 200, {"issues": [{name: one[name] for name in ("id", "name", "sequence_id")}
                                        for one in self.things.values() if query["search"] in one["name"]]}
            case ["work-items", key]:
                return self.one(f"id-{key}", query)
            case ["projects", _, "members"]:
                return 200, self.people
            case ["projects", id_, "states"]:
                return 200, self.page([{"id": f"id-{word}", "name": word, "group": group}
                                       for word, group in GROUPS.items()], query)
            case ["projects", id_, "labels"]:
                return 200, self.page([{"id": f"id-{label}", "name": label} for label in (ASKS, PICKED)], query)
            case ["projects", id_, "work-items"] if method == "GET":
                return 200, self.page([self.shown(one, query) for one in self.things.values()
                                       if one["project"] == id_ and not one.get("gone")], query)
            case ["projects", id_, "work-items"]:
                name = id_.removeprefix("id-")
                new = thing(f"{name}-{len(self.things) + 1}", who=[], name=body["name"])
                self.things[new["id"]] = new
                return 201, {"id": new["id"], "sequence_id": new["sequence_id"]}
            case ["projects", _, "work-items", id_] if method == "GET":
                return self.one(id_, query)
            case ["projects", _, "work-items", id_]:
                states = {f"id-{word}": word for word in GROUPS}
                for name, value in body.items():   # the ids of the labels are the whole new set
                    self.things[id_][name] = {
                        "state": lambda v: {"id": v, "name": states[v], "group": GROUPS[states[v]]},
                        "labels": lambda v: [{"id": one, "name": one.removeprefix("id-")} for one in v],
                    }.get(name, lambda v: v)(value)
                return 200, {"id": id_}
            case ["projects", _, "work-items", id_, "relations"] if method == "GET":
                return 200, {"blocking": [], "blocked_by": [
                    {"project_id": f"id-{key.split('-')[0]}", "issue_id": f"id-{key}"}
                    for key in self.things[id_]["blocked_by"]]}
            case ["projects", _, "work-items", id_, "relations"]:
                self.ties.append((id_, body["relation_type"], body["issues"]))
                return 201, []
            case ["projects", _, "work-items", _, "links"]:
                return 200, self.page([], query)
            case ["projects", _, "work-items", id_, "comments"] if method == "GET":
                return 200, self.page(self.things[id_]["comments"], query)
            case ["projects", _, "work-items", id_, "comments"]:
                self.things[id_]["comments"].append({"id": "id-comment", "comment_html": body["comment_html"],
                                                     "actor": GUEST if token == READS else OCTO})
                return 201, {"id": "id-comment"}
            case ["projects", _, "work-items", id_, "comments", comment]:
                its, = (one for one in self.things[id_]["comments"] if one["id"] == comment)
                its["comment_html"] = body["comment_html"]
                return 200, its
        return 404, {"error": "Page not found."}

    def one(self, id_, query):
        its = self.things.get(id_)
        if its and its.get("hidden"):
            return 403, {"detail": "You do not have permission to perform this action."}
        if not its or its.get("gone"):
            return 404, {"error": "The requested resource does not exist."}
        return 200, self.shown(its, query)

    def shown(self, its, query):
        """The fields that the call names, and an id in place of each thing that it does not expand."""
        def small(value):
            return [one["id"] for one in value] if isinstance(value, list) else value and value["id"]
        expand = query.get("expand", "").split(",")
        its = {name: value for name, value in its.items() if name not in ("blocked_by", "comments", "gone", "hidden")}
        its |= {name: small(its[name]) for name in ("state", "labels", "assignees", "created_by") if name not in expand}
        return {name: its[name] for name in query["fields"].split(",")} if "fields" in query else its

    def page(self, rows, query):
        size, at, _ = map(int, query.get("cursor", "1000:0:0").split(":"))
        size = min(size, int(query.get("per_page", 1000)))
        return {"results": rows[at * size:(at + 1) * size], "next_cursor": f"{size}:{at + 1}:0",
                "next_page_results": len(rows) > (at + 1) * size, "total_count": len(rows)}


@pytest.fixture
def plane():
    """Plane, whose servers stop after the test."""
    made = []

    def make(*things, **over):
        made.append(Plane(*things, **over))
        return made[-1]
    yield make
    for one in made:
        one.server.shutdown()
        one.server.server_close()


@pytest.fixture
def home(tmp_path):
    keys = tmp_path / ".config" / "plane"
    keys.mkdir(parents=True)
    (keys / "read-key").write_text(f"X-API-Key: {READS}\n")
    (keys / "write-key").write_text(f"X-API-Key: {WRITES}\n")
    return tmp_path


@pytest.fixture
def read(home):
    """read(plane, known=["EX-1"], me="mona"): what the reader says, with these settings beside the usual ones."""
    def run(plane, known=(), **settings):
        settings = {"url": plane.url, "workspace": "example", "me": "octo", "projects": {"EX": "octocat/hello"},
                    **settings}
        ask = {"contract": 1, "now": 1798127000, "settings": settings, "me": {"github": "octocat"}, "repos": [],
               "known": list(known), "prs": [], "keep": {}, "answers": []}
        done = subprocess.run([sys.executable, *TOML["read"]["run"][1:]], cwd=PART, input=json.dumps(ask), text=True,
                              capture_output=True, env={"PATH": os.environ["PATH"], "HOME": str(home)}, timeout=30)
        assert (done.returncode, done.stderr) == (0, "") and READS not in done.stdout
        out = json.loads(done.stdout)
        assert "error" not in out or (list(out) == ["error"] and "\n" not in out["error"])
        return out
    return run


def by_key(out):
    return {one["key"]: one for one in out["items"]}


# What an item becomes

def test_an_item_has_all_that_plane_knows_of_it(plane, read):
    out = read(plane(thing("EX-12", priority="high", target_date="2026-12-28")))
    assert (out["whole"], out["said"]) == (True, "1 open")
    (item,) = out["items"]
    assert item.pop("url").endswith("/example/browse/EX-12/")
    assert item == {"key": "EX-12", "title": "Title of EX-12", "state": "open", "word": "Todo", "mine": True,
                    "by": {"name": "octo", "trusted": False}, "repo": "octocat/hello", "marks": [], "needs": [],
                    "priority": 2, "due": "2026-12-28"}


def test_listed_is_what_is_unfinished_and_nobody_elses(plane, read):
    it = plane(thing("EX-1"), thing("EX-2", who=()), thing("EX-3", who=[MONA]), thing("EX-4", who=[MONA, OCTO]),
               thing("EX-5", "Done"), thing("EX-6", "Cancelled"), thing("EX-7", "Backlog"))
    assert {key: one.get("mine") for key, one in by_key(read(it)).items()} == {
        "EX-1": True, "EX-2": None, "EX-4": True, "EX-7": True}


def test_a_known_item_is_given_whatever_its_state_and_whoevers_it_is(plane, read):
    it = plane(thing("EX-3", who=[MONA]), thing("EX-5", "Done"), thing("EX-6", "Cancelled"), thing("EX-8", gone=True))
    out = read(it, known=["EX-3", "EX-5", "EX-6", "EX-8", "EX-99", "CC-1", "octocat/hello#7"])
    assert {key: (one["state"], one["mine"]) for key, one in by_key(out).items()} == {
        "EX-3": ("open", False), "EX-5": ("done", True), "EX-6": ("dropped", True)}


def test_its_state_goes_by_the_group_and_by_the_names_in_the_settings(plane, read):
    it = plane(*(thing(f"EX-{number}", word) for number, word in enumerate(GROUPS, 1)))
    known = [f"EX-{number}" for number in range(1, 7)]
    assert [one["state"] for one in read(it, known)["items"]] == [
        "open", "open", "started", "started", "done", "dropped"]
    out = by_key(read(it, known, landed=["Merged, not deployed"]))
    assert (out["EX-4"]["state"], out["EX-4"]["word"]) == ("landed", "Merged, not deployed")


def test_the_marks_are_two_labels(plane, read):
    out = read(plane(thing("EX-1", labels=[ASKS]), thing("EX-2", labels=["bug", PICKED]),
                     thing("EX-3", labels=["bug"])))
    assert [one["marks"] for one in out["items"]] == [["groomed", "asks"], ["groomed", "picked"], []]


def test_a_label_names_the_repo_before_the_project_does(plane, read):
    it = plane(thing("EX-1"), thing("EX-2", labels=["repo:octocat/notes"]), thing("CC-1"),
               thing("CC-2", labels=["repo: octocat/blog"]), projects=[project("EX"), project("CC")])
    out = by_key(read(it, projects={"EX": "octocat/hello", "CC": ""}))
    assert {key: one.get("repo") for key, one in out.items()} == {
        "EX-1": "octocat/hello", "EX-2": "octocat/notes", "CC-1": None, "CC-2": "octocat/blog"}


def test_nobody_is_trusted_and_nothing_is_called_the_users_own_word(plane, read):
    out = read(plane(thing("EX-1"), thing("EX-2", created_by=MONA), thing("EX-3", created_by=None)))
    assert [one["by"] for one in out["items"]] == [
        {"name": name, "trusted": False} for name in ("octo", "mona", "somebody")]


# What comes first

def test_what_blocks_it_comes_first_and_then_its_sub_items(plane, read):
    it = plane(thing("EX-1", blocked_by=["EX-2", "EX-3"]), thing("EX-2", "Done"),
               thing("EX-3", "In Progress", parent="EX-1"), thing("EX-4", parent="EX-1", who=[MONA]))
    assert by_key(read(it))["EX-1"]["needs"] == [
        {"key": "EX-2", "state": "done"}, {"key": "EX-3", "state": "started"},
        {"key": "EX-4", "state": "open", "sub": True}]


def test_what_blocks_it_from_elsewhere_is_looked_up(plane, read):
    it = plane(thing("EX-1", blocked_by=["CC-1", "CC-2", "EX-9", "OLD-1"]), thing("EX-3", blocked_by=["CC-1"]),
               thing("CC-1"), thing("CC-2", "Done"), thing("EX-9", gone=True), thing("OLD-1", hidden=True),
               projects=[project("EX"), project("CC"), project("OLD", is_member=False, member_role=None)])
    assert by_key(read(it))["EX-1"]["needs"] == [
        {"key": "CC-1", "state": "open"}, {"key": "CC-2", "state": "done"},
        {"key": "one that Plane does not show", "state": "unknown"}]
    assert it.asked.count("GET /api/v1/workspaces/example/projects/id-CC/work-items/id-CC-1/") == 1


def test_a_long_list_is_read_to_its_end(plane, read):
    out = read(plane(*(thing(f"EX-{number}", "Done") for number in range(1, 250)), thing("EX-250")), known=["EX-1"])
    assert (list(by_key(out)), out["whole"], out["said"]) == (["EX-1", "EX-250"], True, "1 open")


def test_a_list_that_changed_while_it_was_read_is_not_whole(plane, read):
    out = read(plane(thing("EX-1"), change=lambda path, status, answer: (
        status, {**answer, "total_count": 2} if path.endswith("/work-items/") else answer)))
    assert (out["whole"], out["said"]) == (False, "1 open; 1 could not be read")


# What it can't read is an error, never a shorter list

@pytest.mark.parametrize("over, says", [
    ({"url": ""}, "url ="), ({"url": "plane.example.org"}, "https://"), ({"me": ""}, "me ="),
    ({"projects": ["EX"]}, "projects ="), ({"projects": {}}, "projects =")])
def test_without_its_settings_it_says_what_to_write(plane, read, over, says):
    it = plane()
    assert says in read(it, **over)["error"] and it.asked == []


@pytest.mark.parametrize("line", [None, "", "\n", READS, f"X-API-Key: {READS}\nX-API-Key: b", f"X-API-Key: {READS} é"])
def test_without_a_token_it_says_where_to_put_one(plane, read, home, line):
    file, it = home / ".config/plane/read-key", plane()
    file.unlink() if line is None else file.write_text(line)
    assert str(file) in read(it)["error"] and "part.toml" in read(it)["error"] and it.asked == []


@pytest.mark.parametrize("over, says", [
    ({"is_member": False, "member_role": None}, "in no project EX of Plane, only in CC"),
    ({"identifier": "OLD"}, "in no project EX of Plane, only in CC, OLD"),
    ({"archived_at": "2026-12-01T00:00:00Z"}, "archived"),
    ({"guest_view_all_features": False}, "Grant view access to all work items for guest users")])
def test_a_project_that_can_not_be_read_whole_is_an_error(plane, read, over, says):
    assert says in read(plane(thing("EX-1"), projects=[project("EX", **over), project("CC")]))["error"]


def test_a_member_needs_no_leave_for_guests(plane, read):
    its = project("EX", member_role=15, guest_view_all_features=False)
    assert list(by_key(read(plane(thing("EX-1"), projects=[its])))) == ["EX-1"]


def test_a_name_that_nobody_has_is_an_error_and_not_somebody_else(plane, read):
    error = read(plane(thing("EX-1")), me="Octo Cat")["error"]
    assert "Octo Cat" in error and "one of factory, mona, octo" in error


@pytest.mark.parametrize("where", ["/projects/", "/members/", "/work-items/", "/relations/", "/id-CC-1/"])
@pytest.mark.parametrize("bad, says", [
    ((429, {"error_message": "RATE_LIMIT_EXCEEDED"}), "API_KEY_RATE_LIMIT"),
    ((401, {"detail": "Authentication credentials were not provided."}), "does not take the token"),
    ((403, {"detail": "Given API token is not valid"}), "does not take the token"),
    ((502, "<html>\nBad Gateway"), 'Plane answered 502 "<html> Bad Gateway"'),
    ((500, f"you sent {READS}"), 'Plane answered 500 "you sent …"'),
    ((302, "https://login.example.org/start?next=x"), "sends this call on to https://login.example.org:"),
    ((200, "<!doctype html>"), "answers with a web page"),
    ((200, {"detail": "something else"}), "can't read")])
def test_one_answer_that_it_can_not_use_is_an_error_for_all(plane, read, where, bad, says):
    it = plane(thing("EX-1", blocked_by=["CC-1"]), thing("CC-1"), projects=[project("EX"), project("CC")],
               change=lambda path, status, answer: bad if path.endswith(where) else (status, answer))
    if (where, bad[0], says) == ("/id-CC-1/", 403, "does not take the token"):
        return   # one that may not be seen, as test_what_blocks_it_from_elsewhere_is_looked_up says
    assert says in read(it)["error"]


def test_a_workspace_that_the_account_is_not_in_is_an_error(plane, read):
    assert "may not see the workspace work" in read(plane(), workspace="work")["error"]


def test_where_nobody_answers_it_asks_for_the_network(plane, read):
    it = plane()
    it.server.shutdown()
    it.server.server_close()
    assert "is this computer in the network" in read(it)["error"]


# With the core

def test_the_core_takes_all_that_it_gives(plane, home, load, monkeypatch):
    it = plane(thing("EX-1", labels=[PICKED], blocked_by=["CC-1", "OLD-1"], target_date="2026-12-28"),
               thing("EX-2", who=()), thing("EX-3", "Done"), thing("CC-1"), thing("OLD-1", hidden=True),
               projects=[project("EX"), project("CC")])
    monkeypatch.setenv("HOME", str(home))
    parts = load("parts")
    settings = {"url": it.url, "workspace": "example", "me": "octo", "projects": {"EX": "octocat/hello"}}
    got = parts.step(parts.Part("plane", PART, TOML, settings), {
        "now": 1798127000, "me": {}, "repos": [], "known": ["EX-3"], "prs": [], "keep": {}, "answers": []})
    assert (got["left_out"], got["whole"], got["said"]) == ({}, True, "2 open")
    assert {one["key"]: (one["closes"], len(one["needs"])) for one in got["items"]} == {
        "EX-1": ("Closes {key}", 2), "EX-2": ("Closes {key}", 0), "EX-3": ("Closes {key}", 0)}


def test_an_item_is_known_by_its_key():
    assert [bool(re.fullmatch(TOML["read"]["key"], w)) for w in (
        "EX-12", "HOME2-12", "A_B-1", "ex-12", "EX-0", "octocat/hello#12")] == [True, True, True, False, False, False]


# part.toml and the words

@pytest.fixture
def run(home):
    """run(plane, "note", 1, "id-x"): the text and the status that the second command of words/note.md gives for EX-12,
    with these values in place of each `<…>` that is left in it, in their order."""
    if not shutil.which("curl"):
        pytest.skip("there is no curl here")

    def make(plane, step, number, *values):
        command = re.findall(r"```\n(.*?)```", WORDS[step], re.S)[number]
        for name, value in (("<item>", "<api>/projects/id-EX/work-items/id-EX-12"),
                            ("<api>", f"{plane.url}/api/v1/workspaces/example")):
            command = command.replace(name, value)
        left = iter(values)
        command = re.sub(r"<[a-z][\w ]*>", lambda _: next(left), command)
        assert list(left) == []
        done = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=30,
                              env={"PATH": os.environ["PATH"], "HOME": str(home)})
        assert (done.returncode, done.stderr) == (0, "")
        return re.fullmatch(r"(.*[]}])(\d*)\s*", done.stdout, re.S).groups()
    return make


def test_the_commands_that_read_give_the_whole_item(plane, run):
    it = plane(thing("EX-12", blocked_by=["EX-9"], comments=[{"id": "id-c", "comment_html": "<p>Factory brief</p>"}]),
               thing("EX-9", name="Say hello first"))
    one = json.loads(run(it, "read", 0, "EX-12")[0])
    assert (one["id"], one["project"], one["state"]["name"], one["assignees"], one["description_html"]) == (
        "id-EX-12", "id-EX", "Todo", [OCTO], "<p>Text of EX-12</p>")
    said = run(it, "read", 1)[0]
    assert "Factory brief" in said and '"blocked_by": [{"project_id": "id-EX", "issue_id": "id-EX-9"}]' in said
    assert json.loads(run(it, "read", 2, "id-EX", "id-EX-9")[0])["description_html"] == "<p>Text of EX-9</p>"
    assert [one["sequence_id"] for one in json.loads(run(it, "groom", 0, "id-EX")[0])["results"]] == [12, 9]
    assert [one["id"] for one in json.loads(run(it, "groom", 1, "hello")[0])["issues"]] == ["id-EX-9"]


def test_the_commands_that_write_do_what_the_board_then_shows(plane, read, run, tmp_path):
    it, file = plane(thing("EX-12", labels=["bug", ASKS])), tmp_path / "body.json"
    file.write_text(json.dumps({"comment_html": "<p>first</p>"}))
    assert run(it, "note", 1, str(file))[1] == "201"
    file.write_text(json.dumps({"comment_html": "<p>second</p>"}))
    assert run(it, "note", 0, "id-comment", str(file))[1] == "200"
    assert it.things["id-EX-12"]["comments"] == [
        {"id": "id-comment", "comment_html": "<p>second</p>", "actor": GUEST}], "changed in place, by the factory's own"

    ids = run(it, "note", 2, "id-EX", "id-EX")[0]
    assert f"id-{PICKED}" in ids and "id-In Progress" in ids
    assert run(it, "note", 3, "id-In Progress", "id-bug", f"id-{PICKED}")[1] == "200"
    (item,) = read(it)["items"]
    assert (item["state"], item["marks"]) == ("started", ["groomed", "picked"])

    assert run(it, "close", 0, "id-Done", "id-bug")[1] == "200"
    (item,) = read(it, known=["EX-12"])["items"]
    assert (item["state"], item["marks"]) == ("done", [])

    file.write_text(json.dumps({"name": "Say goodbye"}))
    new, status = run(it, "file", 0, "id-EX", str(file))
    assert status == "201"
    assert run(it, "file", 1, "id-EX", json.loads(new)["id"], "id-EX-12")[1] == "201"
    assert by_key(read(it))["EX-2"]["title"] == "Say goodbye"
    assert it.ties == [("id-EX-2", "relates_to", ["id-EX-12"])]


def test_the_key_of_a_guest_changes_no_item(plane, run, home):
    (home / ".config/plane/write-key").write_text(f"X-API-Key: {READS}")
    it = plane(thing("EX-12"))
    assert run(it, "close", 0, "id-Done", "id-bug")[1] == "403"
    assert it.things["id-EX-12"]["state"]["name"] == "Todo"


def test_the_words_set_the_labels_that_the_reader_looks_for():
    assert set(re.findall(r"Factory: [a-z ]+", "".join(WORDS.values()))) == {ASKS, PICKED}
