"""The part `linear`, run as the core runs it: its reader answers one JSON object with another, and asks for Linear's
answers round by round. The answers here have the form in which the connector gave them on 2026-12-24."""
import json
import os
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

PART = Path(__file__).resolve().parent.parent / "parts" / "linear"
TOML = tomllib.loads((PART / "part.toml").read_text())
CALLS = TOML["read"]["calls"]["claude.ai Linear"]
WORDS = {p.stem: p.read_text() for p in (PART / "words").glob("*.md")}
WRITES = {"CreateIssue", "UpdateIssue", "PostComment", "EditComment"}
NOW = 1798127000   # 2026-12-24 15:43:20 UTC
MINUTE, DAY = 60, 86400
ASKS, PICKED = "Factory: needs input", "Factory: approach picked"
OCTO, MONA = ({"id": f"id-{name}", "name": name, "role": "user"} for name in ("octo", "mona"))
OVER = ("completed", "canceled", "duplicate")
THIS = {"name": "Cycle 42", "endsAt": "2026-12-28T08:00:00.000Z", "isCurrent": True, "isNext": None}
NEXT = {"name": "Cycle 43", "endsAt": "2027-01-11T08:00:00.000Z", "isCurrent": None, "isNext": True}
LAST = {"name": "Cycle 41", "endsAt": "2026-12-14T08:00:00.000Z", "isCurrent": None, "isNext": None}


def ticket(key, kind="unstarted", word="Todo", labels=(), blocked_by=(), sub_tickets=(), **fields):
    """A ticket of the user's in this cycle, that nothing is said about."""
    return {"identifier": key, "title": f"Title of {key}", "url": f"https://linear.example/{key}", "status": word,
            "statusType": kind, "priority": "No priority", "dueDate": None, "assignee": OCTO, "creator": OCTO,
            "externalUserCreator": None, "cycle": THIS, "pullRequests": [], "comments": [],
            "labels": [{"id": f"id-{name}", "name": name} for name in labels], "relations": [
                {"relationType": "blockedBy", "issue": {"identifier": other, "statusType": state}}
                for other, state in blocked_by],
            "subIssues": {"page": {"hasMore": False}, "items": [
                {"identifier": other, "statusType": state} for other, state in sub_tickets]}, **fields}


def comment(id_, ago, body="Take the second one.", author=OCTO, replies=()):
    """A comment made `ago` seconds before NOW."""
    at = datetime.fromtimestamp(NOW - ago, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {"id": id_, "createdAt": at, "url": f"https://linear.example/#{id_}", "author": author, "body": body,
            "replies": list(replies)}


def chosen(value, select):
    """The fields of `value` that `select` names. Linear refuses one that it does not know, and always gives the id."""
    if isinstance(value, list):
        return [chosen(v, select) for v in value]
    if select is True or value is None:
        return value
    if "items" in value:
        return {**value, "items": chosen(value["items"], select)}
    return {k: value[k] for k in ("id", "trashed") if k in value} | {
        k: chosen(value[k], s if s is True else s["select"]) for k, s in select.items()}


class Linear:
    """`change(call, answer)` may return another answer, or a text in its place; an Exception is a failed call."""

    def __init__(self, *tickets, change=lambda call, answer: answer):
        self.tickets, self.change, self.rounds = list(tickets), change, []

    def answer(self, call):
        assert call["server"] == "claude.ai Linear" and call["tool"] in CALLS
        got = self.change(call, getattr(self, call["tool"])(**call["args"]))
        if isinstance(got, Exception):
            return {**call, "error": str(got)}
        return {**call, "text": got if isinstance(got, str) else json.dumps(got)}

    def GetCurrentUser(self, select):
        return {"user": {"id": OCTO["id"], "teams": [{"id": "id-team", "name": "Example", "key": "EX"}]}}

    def ListIssues(self, view, limit, skip, filter, select):
        assert view == {"type": "All"} and limit <= 50
        found = [t for t in self.tickets if not t.get("trashed") and self.fits(t, filter)]
        shown = found[skip:skip + limit]
        return {"page": {"offset": skip, "count": len(shown), "hasMore": len(found) > skip + limit},
                "issues": chosen(shown, select)}

    def RetrieveEntities(self, entities, selectByType):
        assert len(entities) <= 10
        found = [t for e in entities for t in self.tickets if ("Issue", t["identifier"]) == (e["type"], e["id"])]
        return {"entities": chosen(found, selectByType["Issue"])}

    def fits(self, t, wanted):
        cycle = t["cycle"] or {}
        has = {"statusType": {t["statusType"]}, "labels": {label["name"] for label in t["labels"]},
               "assignee": {"current" if t["assignee"] == OCTO else "somebody" if t["assignee"] else "missing"},
               "cycle": {"active" if cycle.get("isCurrent") else "next" if cycle.get("isNext") else "other"}}
        for field, rule in wanted.items():
            if field == "$or":
                fits = any(self.fits(t, one) for one in rule)
            else:
                (how, values), = rule.items()
                common = has[field] & set([values] if isinstance(values, str) else values)
                fits = {"$is": bool(common), "$any": bool(common), "$not": not common}[how]
            if not fits:
                return False
        return True

    def asked(self, tool):
        return [call["args"] for calls in self.rounds for call in calls if call["tool"] == tool]


def read(linear, keep=None, known=(), now=NOW, **settings):
    """What the reader says in the end, after as many rounds as it needs."""
    ask = {"contract": 1, "now": now, "settings": {"team": "EX", **settings}, "me": {"github": "octocat"}, "repos": [],
           "known": list(known), "prs": [], "keep": keep or {}, "answers": []}
    for _ in range(12):
        done = subprocess.run([sys.executable, *TOML["read"]["run"][1:]], cwd=PART, input=json.dumps(ask), text=True,
                              capture_output=True, env={"PATH": os.environ["PATH"]}, timeout=30)
        assert (done.returncode, done.stderr) == (0, "")
        out = json.loads(done.stdout)
        if "calls" not in out:
            return out
        linear.rounds.append(out["calls"])
        ask["answers"] += [linear.answer(call) for call in out["calls"]]
    raise AssertionError("it asks for ever")


def items(linear, **how):
    return {i["key"]: i for i in read(linear, **how)["items"]}


def one(linear, **how):
    (item,), = [read(linear, **how)["items"]]
    return item


# Which tickets

def test_it_first_asks_who_the_user_is_and_for_the_first_page():
    linear = Linear()
    out = read(linear)
    assert [[c["tool"] for c in calls] for calls in linear.rounds] == [["GetCurrentUser", "ListIssues"]]
    assert (out["items"], out["signals"], out["whole"], out["said"]) == ([], [], True, "0 tickets")


@pytest.mark.parametrize("listed, fields", [
    (True, {"cycle": THIS}), (True, {"cycle": NEXT}), (False, {"cycle": LAST}), (False, {"cycle": None}),
    (True, {"cycle": None, "kind": "started"}), (False, {"kind": "started", "assignee": MONA}),
    (False, {"assignee": MONA}), (False, {"assignee": None}), (False, {"kind": "started", "assignee": None}),
    (True, {"cycle": None, "labels": [ASKS]}), (True, {"cycle": None, "labels": [PICKED]}),
    (True, {"assignee": None, "labels": [PICKED]}), (False, {"assignee": MONA, "labels": [ASKS]}),
    (False, {"cycle": None, "labels": ["Bug"]}),
    *((False, {"kind": kind, "labels": [PICKED]}) for kind in OVER)])
def test_which_tickets_are_listed(listed, fields):
    assert bool(read(Linear(ticket("EX-12", **fields)))["items"]) == listed


def test_a_long_list_is_read_page_by_page_and_a_ticket_that_moves_meanwhile_stands_in_it_once():
    def change(call, answer):
        if call["args"].get("skip") == 0:   # EX-49, the last of the first page, comes again as the first of the second
            linear.tickets.insert(0, ticket("EX-999"))
        return answer
    linear = Linear(*(ticket(f"EX-{n}") for n in range(120)), change=change)
    keys = [i["key"] for i in read(linear, known=["EX-110"])["items"]]
    assert keys == [f"EX-{n}" for n in range(120)]
    assert [a["skip"] for a in linear.asked("ListIssues")] == [0, 50, 100]
    assert not linear.asked("RetrieveEntities"), "EX-110 is on the last page"


def test_a_known_ticket_is_read_by_its_key_whatever_became_of_it():
    linear = Linear(ticket("EX-1"), ticket("EX-2", "completed", "Done"), ticket("EX-3", "canceled", "Canceled"),
                    ticket("EX-4", assignee=MONA), ticket("OPS-5", "started", "Doing", assignee=MONA))
    got = items(linear, known=["EX-1", "EX-2", "EX-2", "EX-3", "EX-4", "OPS-5", "UTF-8", "octocat/hello#12"])
    assert {key: i["state"] for key, i in got.items()} == {
        "EX-1": "open", "EX-2": "done", "EX-3": "dropped", "EX-4": "open", "OPS-5": "started"}
    (asked,) = linear.asked("RetrieveEntities")
    assert [e["id"] for e in asked["entities"]] == ["EX-2", "EX-3", "EX-4", "OPS-5", "UTF-8", "octocat/hello#12"]


def test_known_tickets_are_read_ten_at_a_time_and_side_by_side():
    linear = Linear(*(ticket(f"EX-{n}", "completed", "Done") for n in range(23)))
    assert len(items(linear, known=[f"EX-{n}" for n in range(23)])) == 23
    assert [len(calls) for calls in linear.rounds] == [2, 3]


# What an item says

def test_an_item_with_all_there_is_to_say():
    pr = "https://github.com/octocat/hello/pull/7"
    full = ticket("EX-12", "started", "In Review", ["Bug", PICKED, "repo › octocat/hello"], [("EX-9", "started")],
                  priority="High", dueDate="2026-12-31", creator=MONA, pullRequests=[{"id": "x", "url": pr}])
    assert one(Linear(full)) == {
        "key": "EX-12", "title": "Title of EX-12", "url": "https://linear.example/EX-12", "state": "started",
        "word": "In Review", "by": {"name": "mona", "trusted": True, "user": False}, "repo": "octocat/hello",
        "mine": True,
        "marks": ["groomed", "picked"], "needs": [{"key": "EX-9", "state": "started"}], "prs": [pr], "priority": 2,
        "due": "2026-12-31", "group": {"name": "Cycle 42", "ends": "2026-12-28", "when": "now"}}


def test_what_a_ticket_does_not_say_is_left_out():
    bare = one(Linear(ticket("EX-12", labels=[PICKED], assignee=None, cycle=None)))
    assert not {"repo", "mine", "priority", "due", "group"} & set(bare) and (bare["needs"], bare["prs"]) == ([], [])


@pytest.mark.parametrize("kind, state", [
    ("triage", "open"), ("backlog", "open"), ("unstarted", "open"), ("started", "started"), ("completed", "done"),
    ("canceled", "dropped"), ("duplicate", "dropped"), ("paused", "paused")])
def test_the_state_comes_from_the_kind_of_status_and_a_new_kind_is_passed_on(kind, state):
    got = one(Linear(ticket("EX-12", kind, "Its word")), known=["EX-12"])
    assert (got["state"], got["word"]) == (state, "Its word")


def test_a_ticket_in_the_trash_is_dropped():
    assert one(Linear(ticket("EX-12", "started", "Doing", trashed=True)), known=["EX-12"])["state"] == "dropped"


def test_a_ticket_starts_after_its_sub_tickets():
    t = ticket("EX-12", sub_tickets=[("EX-13", "completed"), ("EX-14", "backlog")])
    assert one(Linear(t))["needs"] == [{"key": "EX-13", "state": "done", "sub": True},
                                       {"key": "EX-14", "state": "open", "sub": True}]


def test_of_the_tickets_related_to_it_only_what_blocks_a_ticket_must_land_first():
    kinds = {"EX-1": "completed", "EX-2": "backlog", "EX-3": "canceled", "EX-4": "paused"}
    t = ticket("EX-12", blocked_by=kinds.items())
    t["relations"] += [{"relationType": kind, "issue": {"identifier": "EX-5", "statusType": "started"}}
                       for kind in ("blocks", "related", "duplicate")]
    assert {n["key"]: n["state"] for n in one(Linear(t))["needs"]} == {
        "EX-1": "done", "EX-2": "open", "EX-3": "dropped", "EX-4": "unknown"}


@pytest.mark.parametrize("labels, marks", [
    ([], []), (["Bug"], []), ([ASKS], ["groomed", "asks"]), ([PICKED], ["groomed", "picked"]),
    ([ASKS, PICKED], ["groomed", "picked", "asks"])])
def test_the_marks_are_two_labels_and_each_says_that_it_is_groomed(labels, marks):
    assert one(Linear(ticket("EX-12", labels=labels)))["marks"] == marks


def test_whose_a_ticket_is():
    linear = Linear(ticket("EX-1"), ticket("EX-2", assignee=None), ticket("EX-3", assignee=MONA))
    assert [i.get("mine") for i in read(linear, known=["EX-2", "EX-3"])["items"]] == [True, None, False]


@pytest.mark.parametrize("who, name, trusted", [
    *(({**MONA, "role": role}, "mona", role in ("owner", "admin", "user"))
      for role in ("owner", "admin", "user", "guest", "app")),
    ({"name": "hubot", "role": None}, "hubot", False), (None, "someone", False)])
def test_who_is_trusted(who, name, trusted):
    by = {"name": name, "trusted": trusted, "user": False}
    linear = Linear(ticket("EX-12", labels=[ASKS], creator=who, comments=[comment("c1", 0, author=who)]))
    out = read(linear)
    assert out["items"][0]["by"] == out["signals"][0]["by"] == by


def test_a_ticket_from_outside_the_workspace_carries_the_name_of_who_wrote_it():
    got = one(Linear(ticket("EX-12", creator=None, externalUserCreator={"id": "x", "name": "lisa"})))
    assert got["by"] == {"name": "lisa", "trusted": False, "user": False}


@pytest.mark.parametrize("key, cycle, when", [
    ("EX-1", THIS, "now"), ("EX-1", NEXT, "next"), ("EX-1", LAST, None),
    ("OPS-1", THIS, None), ("EXTRA-1", NEXT, None)])
def test_only_a_cycle_of_the_users_team_is_what_comes_next(key, cycle, when):
    group = one(Linear(ticket(key, cycle=cycle)), known=[key])["group"]
    assert (group["name"], group["ends"], group.get("when")) == (cycle["name"], cycle["endsAt"][:10], when)


# What was said on a ticket that waits for the user

def said(linear, **how):
    return {s["id"]: s for s in read(linear, **how)["signals"]}


def test_a_new_comment_on_a_ticket_that_asks_is_told():
    linear = Linear(ticket("EX-12", labels=[ASKS], comments=[
        comment("old", 3 * DAY, replies=[comment("reply", MINUTE, "Yes,\n\ndo  " + "that " * 40, MONA)]),
        comment("ours", MINUTE, "**Factory brief** EX-12"), comment("status", MINUTE, "**Factory status**\n5 finish")]))
    assert said(linear, keep={"read": NOW - DAY}) == {"reply": {
        "id": "reply", "kind": "words", "key": "EX-12", "by": {"name": "mona", "trusted": True, "user": False},
        "at": NOW - MINUTE, "url": "https://linear.example/#reply", "text": ("Yes, do " + "that " * 40)[:160]}}


def test_the_user_is_known_by_their_account_not_by_their_name():
    guest = {"id": "id-guest", "name": OCTO["name"], "role": "guest"}
    talk = said(Linear(ticket("EX-12", labels=[ASKS], comments=[
        comment("own", MINUTE), comment("brief", MINUTE, "**Factory brief** EX-12", guest)])))
    assert {i: s["by"] for i, s in talk.items()} == {
        "own": {"name": "octo", "trusted": True, "user": True},
        "brief": {"name": "octo", "trusted": False, "user": False}}


def test_comments_are_read_only_where_a_ticket_asks():
    linear = Linear(ticket("EX-1", labels=[PICKED], comments=[comment("c1", 0)]), ticket("EX-2", labels=[ASKS]),
                    ticket("EX-3", labels=[ASKS], assignee=MONA, comments=[comment("c3", 0)]))
    assert said(linear, known=["EX-3"]) == {}
    assert [([e["id"] for e in a["entities"]], "comments" in a["selectByType"]["Issue"])
            for a in linear.asked("RetrieveEntities")] == [(["EX-2"], True), (["EX-3"], False)]


def test_new_is_what_was_written_since_the_last_read_or_while_it_ran():
    comments = [comment("before", 71 * MINUTE), comment("while", 69 * MINUTE)]
    linear = Linear(ticket("EX-12", labels=[ASKS], comments=comments))
    assert list(said(linear, keep={"read": NOW - 60 * MINUTE})) == ["while"]
    assert said(linear) == {}, "a first read tells nothing old"


def test_a_comment_is_told_until_the_ticket_no_longer_asks():
    asks = ticket("EX-12", labels=[ASKS], comments=[comment("c1", MINUTE)])
    keep = {}
    for day in range(3):
        keep = read(Linear(asks), now=NOW + day * DAY, keep=keep)["keep"]
        assert keep == {"read": NOW + day * DAY, "asks": ["EX-12"], "told": ["c1"]}
    out = read(Linear(ticket("EX-12", comments=asks["comments"])), now=NOW + 3 * DAY, keep=keep)
    assert (out["signals"], out["keep"]) == ([], {"read": NOW + 3 * DAY, "asks": [], "told": []})


def test_an_old_comment_is_no_answer_to_the_next_question():
    old, new = comment("old", ago=2 * MINUTE), comment("new", ago=-2 * MINUTE)
    keep = read(Linear(ticket("EX-12", comments=[old])))["keep"]
    asks = Linear(ticket("EX-12", labels=[ASKS], comments=[old, new]))
    assert list(said(asks, keep=keep, now=NOW + 5 * MINUTE)) == ["new"]


# What it can't read is an error, never a shorter list

def test_without_a_team_it_says_what_to_write():
    assert 'team = "EX"' in read(Linear(), team="")["error"]


def test_a_team_the_user_is_not_in_is_named_with_those_they_are_in():
    error = read(Linear(ticket("EX-1")), team="OPS")["error"]
    assert "OPS" in error and "only in EX" in error


@pytest.mark.parametrize("tool", ["GetCurrentUser", "ListIssues", "RetrieveEntities"])
@pytest.mark.parametrize("bad, told", [
    (lambda answer: RuntimeError("MCP error:\nnot signed in"), 'Linear answered "MCP error: not signed in"'),
    (lambda answer: "Error: result (90,000 characters) exceeds the limit", "can't read"),
    (lambda answer: json.loads(re.sub('"(name|key|issues|entities)"', '"renamed"', json.dumps(answer))), "can't read")])
def test_an_answer_it_can_not_use_is_an_error(tool, bad, told):
    linear = Linear(ticket("EX-1", labels=[ASKS], comments=[comment("c1", 0)]),
                    change=lambda call, answer: bad(answer) if call["tool"] == tool else answer)
    out = read(linear)
    assert list(out) == ["error"] and told in out["error"] and "\n" not in out["error"]


# part.toml and the words

def test_a_ticket_is_known_by_its_key():
    assert [bool(re.fullmatch(TOML["read"]["key"], w)) for w in ("EX-12", "HOME2-12", "ex-12", "octocat/hello#12")] == [
        True, True, False, False]


def test_every_tool_that_the_words_name_exists_and_a_worker_may_use_all_but_the_writing_ones():
    named = {w for text in WORDS.values() for w in re.findall(r"`((?:[A-Z][a-z]+){2,})`", text)}
    assert WRITES < named and named - WRITES <= set(CALLS)
    reading = "Aggregate|Check|Describe|Extract|Get|List|Query|Read|Retrieve|Search|View"
    assert [tool for tool in CALLS if not re.match(reading, tool)] == []


def test_the_calls_in_the_words_are_whole_and_set_the_labels_that_the_reader_looks_for():
    blocks = [json.loads(block) for text in WORDS.values() for block in re.findall(r"```json\n(.*?)```", text, re.S)]
    assert len(blocks) == sum(text.count("```json") for text in WORDS.values())
    assert set(re.findall(r"Factory: [a-z ]+", "".join(WORDS.values()))) == {ASKS, PICKED}
