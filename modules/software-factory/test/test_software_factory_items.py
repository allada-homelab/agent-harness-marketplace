"""scripts/items.py: what items.json holds after a read, the items proposed for "next up", and when to ask to groom.

The sidebar, the pauses and the words of the steps are stand-ins that do just what `write` needs of them."""
import json
import re
import sys
from types import SimpleNamespace

import pytest

HOUR = 3600
PICKED, ASKS = ("groomed", "picked"), ("groomed", "asks")


def item(key, when="now", pri=0, due=None, marks=(), mine=True, needs=(), **over):
    """An item as `parts.step` gives it; `needs`: (key, state)."""
    group = {"name": f"Cycle {when}", "ends": "2026-12-31", "when": when} if when else None
    return {"key": key, "title": f"ticket {key}", "url": f"https://tracker.example/{key}", "state": "open",
            "word": "Todo", "by": {"name": "mona", "trusted": True}, "mine": mine, "marks": list(marks), "due": due,
            "priority": pri or None, "group": group, "needs": [{"key": k, "state": s} for k, s in needs], **over}


@pytest.fixture
def factory(load, world, monkeypatch):
    """`read(items, order)`: one read whose tickets are `items`, with that Focus order in user.md. Gives the new state,
    and the lines the watcher would print now that it has not printed yet."""
    ship, store, names = load("ship"), load("store"), load("names")
    off, asked, watched = [], [], {"ready": []}

    def focus_order(text, tickets):
        lines = [line[2:] for line in text.splitlines() if line.startswith("- ")]
        return [{"refs": names.find(re.sub(r"\[.*?\]", "", line), tickets),
                 "hold": "[hold]" in line, "you": "[you]" in line} for line in lines]

    def current(now, state):
        known, view = items.known(state), {**dict.fromkeys(("focus", "asks", "agents", "stalled"), []),
                                              "next": [], **watched}
        for one in focus_order(store.user(), known):
            key = one["refs"][0] if one["refs"] else ""
            tags = items.tags(known.get(key), one["hold"], one["you"])
            if not one["you"]:
                view["focus" if tags == ["needs input"] else "next"].append({"key": key, "tags": tags})
        return view

    for name, stand_in in {
            "sidebar": SimpleNamespace(focus_order=focus_order, current=current),
            "pauses": SimpleNamespace(active=lambda pauses, now: {t for t, p in pauses.items() if p["until"] > now}),
            "words": SimpleNamespace(off=lambda step, repo, settings: (step, repo) in off,
                                     trackers_of=lambda key, item, setup: re.fullmatch(r"(EX|DOC)-\d+", key))}.items():
        monkeypatch.setitem(sys.modules, name, stand_in)
    items = load("items")

    other = world.config / "parts/ticket-files/part.toml"
    other.parent.mkdir(parents=True)
    other.write_text('contract = 1\nabout = "More"\n[read]\nrun = ["true"]\ngives = ["items"]\nkey = "DOC-[0-9]+"\n')

    def on(*names, more=""):
        world.settings(user=f"version = 1\n[on]\nparts = {json.dumps(names)}\n{more}")
    on("linear", "ticket-files")

    def write(answers, order=(), at=world.now):
        store.USER().parent.mkdir(exist_ok=True)
        store.USER().write_text("## Focus order\n\n" + "".join(f"- {line}\n" for line in order))
        state = items.write({part: {"left_out": {}, **answer} for part, answer in answers.items()}, at)
        assert state == items.read()
        lines = items.asks(state, at)
        asked[:] = [i for i in asked if i in lines]
        new = [i for i, line in lines.items() if line and i not in asked]
        asked.extend(new)
        return state, "\n".join(dict.fromkeys(lines[i] for i in new))

    def read(listed, order=(), at=world.now):
        return write({"linear": {"items": listed, "whole": True}}, order, at)

    def cli(capsys, *args, at=world.now):
        monkeypatch.setattr(items.time, "time", lambda: at)
        items.main(list(args))
        return capsys.readouterr().out.strip()

    def landed(*keys, at=world.now, wholly=True):
        monkeypatch.setattr(items.time, "time", lambda: at)
        items.merged(keys, keys if wholly else ())

    return SimpleNamespace(items=items, store=store, ship=ship, read=read, write=write, landed=landed, cli=cli, off=off,
                           on=on, watched=watched)


def lists(state):
    return state["suggested"], state["unclear"]


MINE = [item("EX-1", marks=PICKED), item("EX-2", marks=PICKED)]
POOL = [item("EX-21", pri=3, due="2026-12-20"), item("EX-22", pri=1), item("EX-23", pri=2),
        item("EX-24", when="next", pri=1, due="2026-12-16"), item("EX-25", pri=1, mine=False),
        item("EX-26", marks=ASKS)]
READY = item("EX-27", marks=PICKED)
FOUR = ["EX-1 one", "EX-2 two", "EX-26 three", "EX-21 four"]
FIVE = ["EX-1 one", "EX-2 two", "EX-27 three", "EX-21 four", "EX-22 five"]


# --- what a read leaves in items.json

def test_an_item_as_items_json_has_it(factory):
    pull = "https://github.com/octocat/hello/pull/7"
    given = item("EX-1", pri=2, due="2026-12-20", marks=PICKED, repo="octocat/hello", prs=[pull],
                 needs=[("EX-2", "open"), ("EX-3", "done"), ("its blockers could not be read", "unknown")])
    state, _ = factory.read([given])
    assert state["tickets"] == {"EX-1": {
        "title": "ticket EX-1", "url": "https://tracker.example/EX-1", "part": "linear", "repo": "octocat/hello",
        "repo_path": None, "due": "2026-12-20", "priority": 2, "groomed": True, "picked": True, "needs_input": False,
        "closes": None, "prs": [pull], "needs": given["needs"],
        "blocked_by": ["EX-2", "its blockers could not be read"], "state": "open", "status": "Todo", "done": False,
        "landed": False, "group": given["group"], "mine": True, "trusted": True}}
    assert state["written_at"] == "2026-12-24T15:43:20+00:00"


def test_an_item_with_only_what_it_must_have(factory):
    bare = {name: item("EX-1")[name] for name in ("key", "title", "url", "state", "word")}
    state, _ = factory.read([{**bare, "by": {"name": "hubot", "trusted": False}}])
    one = state["tickets"]["EX-1"]
    assert (one["mine"], one["priority"], one["prs"], one["needs"]) == (None, 0, [], [])
    assert one["group"] is None
    assert not (one["groomed"] or one["picked"] or one["needs_input"] or one["trusted"])


def test_groomed_is_any_of_the_marks_and_mine_is_what_the_part_says(factory):
    tickets = factory.read(MINE + POOL)[0]["tickets"]
    assert {key: (t["groomed"], t["picked"], t["mine"]) for key, t in tickets.items()} == {
        "EX-1": (True, True, True), "EX-2": (True, True, True), "EX-21": (False, False, True),
        "EX-22": (False, False, True), "EX-23": (False, False, True), "EX-24": (False, False, True),
        "EX-25": (False, False, False), "EX-26": (True, False, True)}


def test_a_step_that_is_off_for_a_repo_counts_as_done(factory):
    factory.off += [("groom", "octocat/notes"), ("pick", "octocat/hello")]
    listed = [item("EX-1", repo="octocat/notes"), item("EX-2", repo="octocat/hello"),
              item("EX-3", repo="octocat/hello", marks=["groomed"]), item("EX-4")]
    tickets = factory.read(listed)[0]["tickets"]
    assert tickets["EX-1"]["groomed"]
    assert [factory.items.tags(tickets[key]) for key in ("EX-1", "EX-2", "EX-3", "EX-4")] == [
        ["ready"], ["not groomed"], ["ready"], ["not groomed"]]


def test_an_item_that_is_over_leaves_the_list_and_is_kept_as_done(factory):
    listed = [item("EX-81", needs=[("EX-82", "open"), ("EX-83", "done")]), item("EX-84", mine=None, when="next"),
              item("EX-85", mine=False, when=None), item("EX-86", state="done", word="Done"),
              item("EX-87", state="dropped", word="Duplicate")]
    state, _ = factory.read(listed)
    assert state["done"] == ["EX-86", "EX-87"] and sorted(state["tickets"]) == ["EX-81", "EX-84", "EX-85"]
    assert state["tickets"]["EX-81"]["blocked_by"] == ["EX-82"]
    assert factory.items.known().keys() == {"EX-81", "EX-84", "EX-85", "EX-86", "EX-87"}


def test_the_next_read_starts_over(factory):
    """What it does not list is gone, and what was done and is open again blocks again."""
    factory.read([item("EX-81"), item("EX-84", when="next"), *(item(k, state="done") for k in ("EX-86", "EX-87"))])
    state, _ = factory.read([item("EX-86", needs=[("EX-87", "started")])])
    assert list(state["tickets"]) == ["EX-86"]
    assert state["done"] == [] and state["tickets"]["EX-86"]["blocked_by"] == ["EX-87"]


def test_a_need_that_is_known_to_be_over_does_not_block_when_nobody_can_see_it(factory):
    factory.read([item("EX-86", state="done", word="Done")])
    state, _ = factory.read([item("EX-1", needs=[("EX-86", "unknown"), ("EX-9", "unknown")])])
    assert state["tickets"]["EX-1"]["blocked_by"] == ["EX-9"]


def test_an_item_without_a_needed_field_is_refused_and_nothing_is_written(factory):
    factory.read(MINE)
    was = factory.store.ITEMS().read_text()
    half = item("EX-88")
    del half["word"]
    with pytest.raises(KeyError):
        factory.read([half])
    assert factory.store.ITEMS().read_text() == was


def test_an_ask_that_no_tracker_holds_is_not_marked_done(factory, capsys):
    factory.read([item("EX-1")])
    with pytest.raises(factory.ship.Fail, match="dark-mode is no item of a tracker"):
        factory.cli(capsys, "done", "dark-mode")
    assert factory.items.read()["done"] == []


def test_an_ask_that_no_tracker_holds_can_be_groomed(factory, capsys):
    factory.read([item("EX-1")])
    assert factory.cli(capsys, "groomed", "dark-mode") == "dark-mode groomed"
    assert factory.items.read()["groomed"] == ["dark-mode"]


def test_a_mark_for_a_key_that_nobody_lists_is_noted_and_said_to_be_one(factory, capsys):
    """It may be new, or not the right one."""
    factory.read([item("EX-1")])
    assert factory.cli(capsys, "picked", "EX-2") == (
        "EX-2 picked, but no open item on your lists is called so: is the key right?")
    state, _ = factory.read([item("EX-1"), item("EX-2")])
    assert factory.items.tags(state["tickets"]["EX-2"]) == ["ready"]


def test_a_landed_item_holds_up_nobody_and_stays_until_it_is_done(factory):
    listed = [item("EX-1", state="landed", word="To release", marks=PICKED), item("EX-2", needs=[("EX-1", "landed")])]
    state, _ = factory.read(listed)
    one = state["tickets"]["EX-1"]
    assert (one["landed"], one["done"], state["done"]) == (True, True, ["EX-1"])
    assert state["tickets"]["EX-2"]["blocked_by"] == []
    assert factory.items.tags(one) == []   # no worker starts on it
    assert state["pool"] == ["EX-2"]


# --- several parts

def test_a_failed_read_leaves_the_items_of_its_part_and_no_others(factory):
    files = {"items": [item("DOC-1", when=None)], "whole": True}
    factory.write({"linear": {"items": MINE, "whole": True}, "ticket-files": files})
    state, _ = factory.write({"ticket-files": {"items": [item("DOC-2", when=None)], "whole": True}})
    assert sorted(state["tickets"]) == ["DOC-2", "EX-1", "EX-2"]


def test_the_items_of_a_part_that_is_switched_off_are_gone_at_once(factory, world):
    factory.write({"linear": {"items": [*MINE, item("EX-51")], "whole": True}})
    assert factory.items.read()["groom_prompt"]
    factory.on("ticket-files")
    state = factory.items.load(world.now)
    assert (state["tickets"], state["pool"], factory.items.asks(state, world.now)) == ({}, [], {})
    assert factory.items.known() == {}


def test_a_part_that_is_switched_on_again_has_its_items_with_the_next_read(factory):
    factory.read(MINE)
    factory.on("ticket-files")
    factory.write({"ticket-files": {"items": [item("DOC-1")], "whole": True}})
    factory.on("linear", "ticket-files")
    assert sorted(factory.read(MINE)[0]["tickets"]) == ["DOC-1", "EX-1", "EX-2"]


@pytest.mark.parametrize("line", ["parts = [", 'parts = ["liner", "ticket-files"]'])
def test_a_mistake_in_the_settings_takes_no_items_away(factory, world, line):
    """While it stands, nobody can say which parts are off."""
    factory.read(MINE)
    world.settings(user=f"version = 1\n[on]\n{line}\n")
    state, _ = factory.write({"ticket-files": {"items": [item("DOC-1")], "whole": True}})
    assert sorted(state["tickets"]) == ["DOC-1", "EX-1", "EX-2"]


def test_what_a_half_answer_leaves_out_stays(factory):
    factory.read([*MINE, item("EX-3")])
    half = {"items": [item("EX-1", word="Doing"), item("EX-3", state="done", word="Done")], "whole": False}
    state, _ = factory.write({"linear": half})
    assert {key: t["status"] for key, t in state["tickets"].items()} == {"EX-1": "Doing", "EX-2": "Todo"}


def test_an_entry_that_could_not_be_used_leaves_its_item_as_it_was(factory):
    factory.read([*MINE, item("EX-3")])
    state, _ = factory.write({"linear": {"items": MINE[:1], "whole": True, "left_out": {"EX-2": "it has no `word`"}}})
    assert sorted(state["tickets"]) == ["EX-1", "EX-2"]


def test_an_item_that_two_parts_list_belongs_to_the_first_and_the_second_is_told_so(factory):
    first, second = ({"items": [item("EX-1", word=word)], "whole": True, "left_out": {}} for word in ("Todo", "Draft"))
    factory.write({"linear": first, "ticket-files": second})
    assert second["left_out"] == {"EX-1": "the part linear lists it too"}
    # Also when the second has finished before the first is read again.
    state, _ = factory.write({"ticket-files": second})
    assert (state["tickets"]["EX-1"]["part"], state["tickets"]["EX-1"]["status"]) == ("linear", "Todo")


def test_what_a_failed_read_left_is_blocked_by_nothing_that_is_done_now(factory):
    factory.write({"linear": {"items": [item("EX-1", needs=[("DOC-1", "open")])], "whole": True}})
    state, _ = factory.write({"ticket-files": {"items": [item("DOC-1", state="done")], "whole": True}})
    assert state["tickets"]["EX-1"]["blocked_by"] == []


def test_tags_go_by_a_fresh_read_only_names_by_any(factory, world):
    now, late = world.now, world.now + 2 * HOUR
    factory.write({"linear": {"items": MINE, "whole": True}, "ticket-files": {"items": [item("DOC-1")], "whole": True}})
    assert factory.items.load(late) and factory.items.load(late + 1) is None
    # One part answers, the other has not for more than two hours.
    factory.write({"ticket-files": {"items": [item("DOC-1")], "whole": True}}, at=late + 1)
    assert sorted(factory.items.load(late + 1)["tickets"]) == ["DOC-1", "EX-1", "EX-2"]
    reads = {"linear": {"read": now, "error": "signed out"}, "ticket-files": {"read": late + 1}}
    factory.store.save(factory.store.READS(), {"parts": reads})
    assert sorted(factory.items.load(late + 1)["tickets"]) == ["DOC-1"]
    assert sorted(factory.items.known()) == ["DOC-1", "EX-1", "EX-2"]


def test_an_item_of_a_part_that_was_not_read_for_long_is_not_proposed(factory, world):
    late = world.now + 2 * HOUR + 1
    factory.write({"linear": {"items": [item("EX-21", pri=1)], "whole": True},
                   "ticket-files": {"items": [item("DOC-1", pri=2)], "whole": True}}, at=late)
    factory.store.save(factory.store.READS(), {"parts": {"linear": {"read": world.now}, "ticket-files": {"read": late}}})
    state = factory.items.load(late)
    assert (state["pool"], state["suggested"]) == (["DOC-1"], ["DOC-1"])
    assert "EX-21" not in " ".join(factory.items.asks(state, late))


def test_before_the_first_read_there_is_nothing(factory, world):
    assert factory.items.read() is None and factory.items.load(world.now) is None and factory.items.known() == {}


# --- tags

def test_what_the_user_does_or_holds_is_no_workers(factory):
    tickets, tags = factory.read(MINE + POOL)[0]["tickets"], factory.items.tags
    assert [tags(tickets[key], you=True) for key in ("EX-1", "EX-21", "EX-26")] == [[], [], []]
    assert tags(tickets["EX-1"], hold=True, you=True) == ["on hold"]
    assert [tags(tickets[key]) for key in ("EX-1", "EX-21", "EX-26")] == [["ready"], ["not groomed"], ["needs input"]]
    assert tags(None) == []


def test_the_users_pick_and_the_users_answer_are_both_waited_for(factory):
    listed = [item("EX-1", marks=["groomed"]), item("EX-2", marks=[*PICKED, "asks"])]
    assert [factory.items.tags(t) for t in factory.read(listed)[0]["tickets"].values()] == [["needs input"]] * 2


# --- what to propose for "next up"

def test_the_users_items_that_are_up_now_fill_next_up_to_five(factory):
    state, said = factory.read(MINE + POOL, FOUR[:2])
    assert lists(state) == (["EX-21", "EX-22", "EX-23"], [])   # by due date, then priority
    assert said.startswith("Suggest (an offer: add to Focus order only on the user's yes): EX-21 ticket EX-21")


@pytest.mark.parametrize("order, suggested", [
    (FIVE[:4], ["EX-22"]),
    (FIVE, []),
    ([*FIVE, "EX-26 six"], []),
    ([*FIVE[:4], "EX-22 five [you]"], ["EX-23"]),   # the user's own work is no row of "next up"
])
def test_only_as_many_as_there_is_room_for(factory, order, suggested):
    assert lists(factory.read([*MINE, *POOL, READY], order)[0]) == (suggested, [])


def test_an_item_that_asks_the_user_takes_no_room(factory):
    state, _ = factory.read(MINE + POOL, FOUR)
    assert lists(state) == (["EX-22", "EX-23"], [])


def test_a_suggestion_is_said_once_until_it_leaves_the_candidates(factory):
    factory.read(MINE + POOL, FOUR)
    state, said = factory.read(MINE + POOL, FOUR)
    assert state["suggested"] == ["EX-22", "EX-23"] and "Suggest" not in said
    _, said = factory.read(MINE + POOL, FOUR[:3])
    assert said.startswith("Suggest (") and said.endswith(": EX-21 ticket EX-21")   # the one that joined, alone
    # "Next up" grows and shrinks as workers take items, and the suggestions with it.
    state, said = factory.read([*MINE, *POOL, READY], FIVE)
    assert state["suggested"] == [] and said == ""
    state, said = factory.read(MINE + POOL, FOUR)
    assert state["suggested"] == ["EX-22", "EX-23"]
    assert "EX-22" in said and "EX-23" not in said   # EX-22 was on the order in between


def test_with_nothing_to_rank_by_the_user_is_asked(factory):
    listed = [*MINE, item("EX-31"), item("EX-32")]
    state, said = factory.read(listed, ["EX-1 one"])
    assert lists(state) == ([], ["EX-2", "EX-31", "EX-32"]) and "Unclear what is next" in said
    state, said = factory.read(listed, ["EX-1 one"])
    assert state["unclear"] == ["EX-2", "EX-31", "EX-32"] and "Unclear" not in said
    _, said = factory.read([*listed, item("EX-33")], ["EX-1 one", "EX-2 two", "EX-26 three"])
    assert said.count("\n") == 0 and said.endswith("EX-31 ticket EX-31, EX-32 ticket EX-32, EX-33 ticket EX-33")


def test_a_tie_at_the_cut_is_asked(factory):
    """With the first few that it is between, never the whole backlog."""
    same = [item(f"EX-4{i}", pri=2) for i in range(1, 8)]
    assert lists(factory.read([*MINE, *same[:4]], FOUR[:2])[0]) == ([], ["EX-41", "EX-42", "EX-43", "EX-44"])
    assert lists(factory.read([*MINE, *same], FOUR[:2])[0]) == ([], ["EX-41", "EX-42", "EX-43", "EX-44", "EX-45"])


def test_what_is_in_a_set_is_not_proposed(factory, load):
    load("asked").write({"at": 0, "name": "notes", "said": "go", "land": "", "items": {"EX-21": {}}})
    assert factory.read(MINE + POOL, FOUR[:2])[0]["pool"] == ["EX-22", "EX-23", "EX-26"]


def test_what_is_paused_is_not_proposed(factory, world):
    until = {"EX-21": world.now + HOUR, "EX-22": world.now - HOUR}
    factory.store.save(factory.store.PAUSES(), {key: {"until": at} for key, at in until.items()})
    assert factory.read(MINE + POOL, FOUR[:2])[0]["pool"] == ["EX-22", "EX-23", "EX-26"]


def test_what_somebody_is_on_is_not_proposed(factory):
    assert factory.read(MINE + POOL, FOUR[:2])[0]["pool"] == ["EX-21", "EX-22", "EX-23", "EX-26"]
    factory.watched.update(agents=[{"key": "EX-21"}], stalled=[{"key": "EX-22"}], asks=[{"key": "EX-26"}])
    factory.store.save(factory.store.WATCH(), {"hello#7": {"tickets": ["EX-23"]}})
    assert factory.read(MINE + POOL, FOUR[:2])[0]["pool"] == []


def test_what_is_in_a_group_that_is_off_is_neither_proposed_nor_counted_for_grooming(factory):
    factory.on("linear", more='groups = ["mine"]\n[groups]\nmine = ["octocat/*"]\nwork = ["example/*"]\n')
    listed = [item("EX-1", repo="octocat/hello", pri=1), item("EX-2", repo="example/app", pri=1), item("EX-3", pri=2)]
    state, _ = factory.read(listed)
    assert state["suggested"] == ["EX-1", "EX-3"] and state["groom_prompt"]["not_groomed"] == 2


def test_what_waits_for_another_item_is_not_proposed(factory):
    held = item("EX-24", pri=1, needs=[("EX-21", "open")])
    freed = item("EX-25", pri=1, needs=[("EX-9", "done")])
    pool = factory.read([*MINE, *POOL, held, freed], FOUR[:2])[0]["pool"]
    assert "EX-25" in pool and "EX-24" not in pool


def test_nobodys_items_are_proposed_and_those_a_stranger_or_a_bot_wrote_come_last(factory):
    bots = item("EX-1", when=None, pri=1, mine=None, by={"name": "weekly[bot]", "trusted": False})
    nobodys = item("EX-2", when=None, pri=3, mine=None)
    assert factory.read([bots, nobodys, item("EX-3", when=None, mine=False)])[0]["pool"] == ["EX-2", "EX-1"]


def test_a_list_without_groups_is_up_now_as_a_whole(factory):
    listed = [item("EX-1", when=None, pri=2), item("EX-2", when=None, pri=1), item("EX-3", when=None, mine=False),
              item("EX-4", when=None, state="landed"), item("EX-5", when="next", pri=3)]
    assert factory.read(listed)[0]["pool"] == ["EX-2", "EX-1", "EX-5"]
    # A group that is now holds for the part that has it, not for the others.
    files = {"items": [item("DOC-1", when=None)], "whole": True}
    grouped = {"items": [*listed, item("EX-6", pri=4)], "whole": True}
    state, _ = factory.write({"linear": grouped, "ticket-files": files})
    assert state["pool"] == ["EX-6", "DOC-1"]


# --- asking the user to groom

def test_fewer_than_two_groomed_items_in_next_up_ask_to_groom(factory, world):
    state, said = factory.read([*MINE, item("EX-51")], ["EX-1 one", "EX-51 two"])
    assert state["groom_prompt"] == {"at": factory.items.iso(world.now), "not_groomed": 1,
                                     "shown_until": factory.items.iso(world.now + 24 * HOUR)}
    assert "Groom prompt: ask the user" in said and "(up now and not groomed: 1)" in said


def test_a_groomed_item_that_waits_for_the_user_is_not_in_next_up(factory):
    assert not factory.read(MINE + POOL, FOUR[:2])[0]["groom_prompt"]
    assert factory.read(MINE + POOL, ["EX-1 one", "EX-26 two"])[0]["groom_prompt"]


def test_paused_items_are_left_out_of_the_count(factory, world):
    factory.store.save(factory.store.PAUSES(), {key: {"until": world.now + 24 * HOUR} for key in ("EX-52", "EX-53")})
    state, _ = factory.read([*MINE, item("EX-51"), item("EX-52"), item("EX-53")], ["EX-1 one", "EX-51 two"])
    assert state["groom_prompt"]["not_groomed"] == 1


def test_it_is_asked_once_per_working_day_and_can_be_put_off(factory, world, capsys):
    listed, order, iso = [*MINE, item("EX-51")], ["EX-1 one", "EX-51 two"], factory.items.iso
    factory.read(listed, order)
    state, said = factory.read(listed, order, at=world.now + 19 * HOUR)
    assert state["groom_prompt"]["at"] == iso(world.now) and "Groom prompt" not in said
    again = world.now + 21 * HOUR
    state, said = factory.read(listed, order, at=again)
    assert state["groom_prompt"]["at"] == iso(again) and "Groom prompt" in said
    assert factory.cli(capsys, "dismiss", at=again + HOUR) == "groom prompt dismissed"
    state, said = factory.read(listed, order, at=again + 2 * HOUR)
    assert state["groom_prompt"] == {**state["groom_prompt"], "at": iso(again), "shown_until": iso(again + HOUR)}
    assert "Groom prompt" not in said
    assert not any(i.startswith("groom") for i in factory.items.asks(state, again + 2 * HOUR))


def test_nobody_is_asked_to_groom_when_nothing_is_left_to_groom(factory, world):
    factory.off.append(("groom", "octocat/notes"))
    factory.read([item("EX-51", repo="octocat/notes")])
    state, said = factory.read([item("EX-51", repo="octocat/notes")], at=world.now + 2 * HOUR)
    assert (state["groom_prompt"], said) == (None, "")


def test_the_question_goes_once_the_last_item_is_groomed_and_the_next_waits_its_day(factory, world):
    first, _ = factory.read([item("EX-51")])
    state, _ = factory.read([item("EX-51", marks=["groomed"])], at=world.now + HOUR)
    assert first["groom_prompt"]["not_groomed"] == 1
    assert not any(i.startswith("groom") for i in factory.items.asks(state, world.now + HOUR))
    state, said = factory.read([item("EX-52")], at=world.now + 2 * HOUR)
    assert state["groom_prompt"]["at"] == first["groom_prompt"]["at"] and "Groom prompt" not in said


def test_the_question_counts_what_is_left_to_groom_now(factory, world):
    first, _ = factory.read([item("EX-51"), item("EX-52")])
    state, said = factory.read([item("EX-51", marks=["groomed"]), item("EX-52")], at=world.now + HOUR)
    assert first["groom_prompt"]["not_groomed"] == 2
    assert state["groom_prompt"] == {**first["groom_prompt"], "not_groomed": 1} and "Groom prompt" not in said


def test_there_may_be_no_question_to_put_off(factory, capsys):
    assert factory.cli(capsys, "dismiss") == "no groom prompt"


def test_two_hours_with_nothing_going_on_ask_to_groom(factory, world):
    listed, order = [*MINE, READY, item("EX-51")], ["EX-1 one", "EX-2 two", "EX-27 three"]
    iso = factory.items.iso
    state, _ = factory.read(listed, order)
    assert state["lull_since"] == iso(world.now) and not state["groom_prompt"]
    state, said = factory.read(listed, order, at=world.now + 2 * HOUR)
    assert "Groom prompt" in said and state["groom_prompt"]["at"] == iso(world.now + 2 * HOUR)
    factory.watched["ready"] = [{"key": "hello#9"}]
    assert factory.read(listed, order, at=world.now + 3 * HOUR)[0]["lull_since"] is None


# --- between two reads

def test_done_frees_what_waited_at_once(factory, capsys):
    listed = [*MINE, item("EX-60", needs=[("EX-61", "started")]), item("EX-61", state="started", word="In Review"),
              item("EX-62", needs=[("EX-61", "started"), ("EX-63", "open")])]
    before, _ = factory.read(listed, ["EX-1 one"])
    assert factory.cli(capsys, "done", "EX-61") == "EX-61 done; no longer blocks: EX-60, EX-62"
    after = factory.items.read()
    tickets = after["tickets"]
    assert (tickets["EX-60"]["blocked_by"], tickets["EX-62"]["blocked_by"]) == ([], ["EX-63"])
    one = tickets["EX-61"]
    assert (one["done"], one["landed"], one["status"], after["done"]) == (True, False, "Done", ["EX-61"])
    assert after["written_at"] == before["written_at"]
    # The tracker has the last word.
    assert factory.read(listed)[0]["tickets"]["EX-60"]["blocked_by"] == ["EX-61"]


def test_done_without_any_read_changes_nothing(factory, capsys):
    assert "nothing to update" in factory.cli(capsys, "done", "EX-61")
    assert not factory.store.ITEMS().exists()


def test_a_merged_closing_pull_request_lands_its_item_whatever_the_tracker_says(factory):
    listed = [item("EX-1", state="started", word="In Review"), item("EX-2", needs=[("EX-1", "started")])]
    factory.read(listed)
    factory.landed("EX-1", "EX-404")
    for state in (factory.items.read(), factory.read(listed)[0], factory.read(listed)[0]):
        one = state["tickets"]["EX-1"]
        assert (one["landed"], one["done"], one["state"], one["status"]) == (True, True, "landed", "In Review")
        assert state["done"] == ["EX-1"] and state["tickets"]["EX-2"]["blocked_by"] == []
    # Somebody took it up again.
    waits = item("EX-2", needs=[("EX-1", "started")])
    state, _ = factory.read([item("EX-1", state="started", word="In Progress"), waits])
    assert (state["tickets"]["EX-1"]["done"], state["done"]) == (False, [])
    assert state["tickets"]["EX-2"]["blocked_by"] == ["EX-1"]


def test_an_item_that_landed_and_was_called_done_does_not_start_again(factory, capsys):
    """Its tracker may say so only later, such as a ticket's file, which changes with a pull request of its own."""
    listed = [item("EX-1"), item("EX-2", needs=[("EX-1", "open")])]
    factory.read(listed)
    factory.landed("EX-1")
    factory.read(listed)
    factory.cli(capsys, "done", "EX-1")
    assert factory.items.finished(factory.items.read()["tickets"]["EX-1"])
    for state in (factory.read(listed)[0], factory.read(listed)[0]):
        assert state["tickets"]["EX-1"]["state"] == "landed" and state["tickets"]["EX-2"]["blocked_by"] == []


def test_what_it_asked_before_the_merge_is_asked_no_more(factory):
    listed = [item("EX-1", marks=ASKS)]
    factory.read(listed)
    factory.landed("EX-1")
    at_once, later = factory.items.read(), factory.read(listed)[0]
    assert [state["tickets"]["EX-1"]["needs_input"] for state in (at_once, later)] == [False, False]


def test_the_word_that_the_merge_itself_gives_an_item_takes_nothing_back(factory, world):
    def lands(seconds, word):
        state, _ = factory.read([item("EX-1", state="started", word=word)], at=world.now + seconds)
        return state["tickets"]["EX-1"]["landed"]
    assert not lands(0, "In Review")
    factory.landed("EX-1", at=world.now + 60)
    assert lands(50, "In Review")   # a read that was under way when it merged
    assert lands(90, "To release") and lands(120, "To release")
    assert not lands(150, "In Progress")


def test_an_item_rests_from_the_merge_of_one_of_its_pull_requests_until_its_word_changes(factory):
    def rests(word):
        one = factory.read([item("EX-1", word=word)])[0]["tickets"]["EX-1"]
        return one["state"] == "open" and one.get("rests", False)
    assert not rests("Todo")
    factory.landed("EX-1", wholly=False)
    assert rests("Next") and rests("Next")   # the merge itself moved it
    assert not rests("Todo")


def test_a_landed_item_goes_when_its_tracker_closes_it(factory):
    """Also where the tracker has one word for all its states."""
    factory.read([item("EX-1")])
    factory.landed("EX-1")
    state, _ = factory.read([item("EX-1", state="done")])
    assert (state["tickets"], state["done"]) == ({}, ["EX-1"])


def test_groomed_stays_over_the_reads(factory, capsys):
    listed = [*MINE, item("EX-71")]
    factory.read(listed)
    assert factory.cli(capsys, "groomed", "EX-71") == "EX-71 groomed"
    assert factory.items.read()["tickets"]["EX-71"]["groomed"]
    for _ in range(2):
        state, _ = factory.read(listed)
        assert state["tickets"]["EX-71"]["groomed"] and state["groomed"] == ["EX-71"]


@pytest.mark.parametrize("marks", [(), ["groomed"], ["asks"]])
def test_what_the_user_picked_or_answered_stays_over_the_reads(factory, capsys, marks):
    """For an item whose tracker has no mark for it."""
    listed = [item("EX-71", marks=marks), item("EX-72", marks=ASKS)]
    factory.read(listed)
    assert factory.cli(capsys, "picked", "EX-71") == "EX-71 picked"
    at_once, later, last = factory.items.read(), factory.read(listed)[0], factory.read(listed)[0]
    assert [factory.items.tags(state["tickets"]["EX-71"]) for state in (at_once, later, last)] == [["ready"]] * 3
    assert factory.items.tags(last["tickets"]["EX-72"]) == ["needs input"]


def test_an_older_version_noted_no_pick(factory, capsys):
    state, _ = factory.read([item("EX-71")])
    del state["picked"]
    factory.store.save(factory.store.ITEMS(), state)
    factory.read([item("EX-71")])
    factory.cli(capsys, "picked", "EX-71")
    assert factory.items.tags(factory.items.read()["tickets"]["EX-71"]) == ["ready"]


def test_a_question_that_came_after_the_pick_is_still_asked(factory, capsys):
    factory.read([item("EX-71")])
    factory.cli(capsys, "picked", "EX-71")
    state, _ = factory.read([item("EX-71", marks=["asks"], word="Needs a decision")])
    assert factory.items.tags(state["tickets"]["EX-71"]) == ["needs input"]


@pytest.mark.parametrize("what", ["groomed", "picked"])
def test_what_is_noted_needs_a_first_read(factory, capsys, what):
    with pytest.raises(factory.ship.Fail, match="no items have been read yet"):
        factory.cli(capsys, what, "EX-71")


def test_a_key_may_be_written_short_and_in_any_capitals(factory, capsys):
    factory.read([item("octocat/hello#12"), item("EX-1"), item("hello#EX-41b", marks=["asks"])])
    assert factory.cli(capsys, "picked", "EX-41b") == "hello#EX-41b picked"
    assert factory.cli(capsys, "groomed", "hello#12") == "octocat/hello#12 groomed"
    assert factory.cli(capsys, "groomed", "ex-1") == "EX-1 groomed"
    assert factory.cli(capsys, "done", "EX-404") == "EX-404 done; no longer blocks: none"


def test_what_is_written_is_plain_json(factory):
    state, _ = factory.read(MINE + POOL)
    assert json.loads(factory.store.ITEMS().read_text()) == state
