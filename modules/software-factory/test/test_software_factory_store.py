"""scripts/store.py: where the files of the state folder are, and how one is read and written."""
import json

import pytest


@pytest.fixture
def store(load):
    return load("store")


def test_each_file_is_looked_for_where_the_state_folder_is_now(store, world, monkeypatch):
    assert store.ITEMS() == store.path("items.json") == world.state / "items.json"
    monkeypatch.setenv("SOFTWARE_FACTORY_STATE", str(world.tmp / "elsewhere"))
    assert store.ITEMS() == world.tmp / "elsewhere" / "items.json"


def test_no_two_names_share_a_file(store):
    places = (store.USER, store.ITEMS, store.READS, store.REVIEWS, store.PAUSES, store.PAUSE_ALL, store.WATCH,
              store.REPORTED, store.LOCK, store.LIVE, store.READ, store.LAST_PROMPT)
    assert len({place() for place in places}) == len(places)


def test_what_is_saved_is_read_back_and_a_missing_file_is_empty(store, world):
    assert store.load(store.PAUSES()) == {}
    assert store.load(store.ITEMS(), lambda: None) is None
    store.save(store.PAUSES(), {"EX-12": {"note": "über"}})   # makes the folder too
    assert store.load(store.PAUSES()) == {"EX-12": {"note": "über"}}


def test_a_save_that_fails_leaves_the_old_file(store, world):
    store.save(store.ITEMS(), {"a": 1})
    with pytest.raises(TypeError):
        store.save(store.ITEMS(), {"a": object()})
    assert store.load(store.ITEMS()) == {"a": 1}


def test_a_file_is_never_seen_half_written(store, world, monkeypatch):
    """The new text goes to a file of its own, which then takes the old one's place."""
    store.save(store.ITEMS(), {"a": 1})
    seen, replace = [], type(world.state).replace

    def watched(half, target):
        seen.append((json.loads(target.read_text()), json.loads(half.read_text())))
        return replace(half, target)
    monkeypatch.setattr(type(world.state), "replace", watched)
    store.save(store.ITEMS(), {"a": 2})
    assert seen == [({"a": 1}, {"a": 2})]
    assert [path.name for path in world.state.iterdir()] == ["items.json"]


def test_a_file_that_cannot_be_read_says_so_in_one_line(store, load, world):
    world.state.mkdir()
    store.READS().write_text("{")
    with pytest.raises(load("ship").Fail) as told:
        store.load(store.READS())
    assert str(store.READS()) in str(told.value) and "move it away" in str(told.value) and "\n" not in str(told.value)


def test_the_users_own_file(store, world):
    assert store.user() == ""
    world.state.mkdir()
    store.USER().write_text("## Focus order\n\n- EX-12 größer\n", encoding="utf-8")
    assert store.user() == "## Focus order\n\n- EX-12 größer\n"
