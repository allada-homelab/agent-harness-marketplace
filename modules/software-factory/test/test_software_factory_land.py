"""scripts/land.py with the real pr-flow, against a small GitHub that keeps its branches in real git repos
(software_factory_hub.py). What counts is what the default branch holds in the end, and every line that was said."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from software_factory_hub import Hub

HELLO, NOTES = "octocat/hello", "octocat/notes"
MODULE = Path(__file__).resolve().parent.parent
PR_FLOW = MODULE.parent / "pr-flow" / "bin"
HUB = Path(__file__).resolve().parent / "software_factory_hub.py"
MUST_RUN = 'version = 1\n[repo."octocat/*"]\nmust_run = ["lint"]\n'


@pytest.fixture
def github(load, world, monkeypatch, capsys):
    """`repo(…)`: a repo with a first commit. `pr(7, {"a.py": "…"})`: one of its PRs. `agree(7, 8)`: the yes to them, as
    `yes` notes it, with the lines of their texts that it `holds` answered; returns its number. `land(1)`: (whether all
    landed, the lines). `start(1)`: the same as a program of its own, which `kill` ends. `lose("pr merge")`: GitHub does
    not answer this call of gh, a pattern, `times` times: `since` a write that begins like this, after the first `skip`;
    `when="after"`: it did what the call asks for."""
    root = world.tmp / "github"
    root.mkdir()
    world.state.mkdir()
    world.gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{HUB}" "$@"\n')
    config = world.tmp / "gitconfig"
    config.write_text(f'[user]\n\tuseConfigOnly = true\n[url "{root}/"]\n\tinsteadOf = https://github.com/\n')
    for name, value in {"HUB": root, "PR_FLOW_GH": world.gh, "PR_FLOW_SLEEP": "0", "GIT_CONFIG_GLOBAL": config,
                        "GIT_CONFIG_SYSTEM": os.devnull, "PATH": f"{PR_FLOW}:{os.environ['PATH']}"}.items():
        monkeypatch.setenv(name, str(value))
    monkeypatch.setattr(load("land"), "PAUSE", 0)
    monkeypatch.setattr(load("land"), "LOOKS", 6)
    monkeypatch.setattr(load("land"), "LONGEST", 60)   # a wait that never ends is a failed test, not six hours
    g = SimpleNamespace(root=root, world=world, settings=world.settings)

    def repo(name=HELLO, **over):
        hub = Hub(root, name).create(**over)
        hub.commit("main", {"README.md": "Hello\n", "a.py": "a\n", "b.py": "b\n"}, text="First")
        return hub

    def pr(number, files, name=HELLO, onto="main", **over):
        with Hub(root, name) as hub:
            hub.commit(over.get("head", f"feat/{number}"), files, onto=onto, text=f"Work {number}")
            return hub.open(number, over.pop("head", f"feat/{number}"), **over)

    def agree(*numbers, name=HELLO, after=None, lands=(), holds=(), then=()):
        with Hub(root, name) as hub:
            lands = [*lands, *({"url": hub.url(n), "sha": hub.st["prs"][str(n)]["sha"], "holds": holds, "then": then,
                                "after": [lower if isinstance(lower, str) else hub.url(lower)
                                          for lower in (after or {}).get(n, ())]} for n in numbers)]
        g.lands = lands
        return load("yes").note({"at": world.now, "session": "here", "list": 1, "said": "merge them", "lands": lands,
                                 "deploys": [], "asked": []})

    def land(number):
        capsys.readouterr()
        return load("land").land(number), capsys.readouterr().out.splitlines()

    def start(number):
        p = subprocess.run([sys.executable, str(MODULE / "bin/software-factory"), "land", str(number)],
                           capture_output=True, text=True, timeout=50, start_new_session=True)
        return p.returncode, p.stdout.splitlines(), p.stderr

    def state(name=HELLO):
        with Hub(root, name) as hub:
            return SimpleNamespace(**hub.st, hub=hub, files=hub.files(hub.tip("main")),
                                   states={int(n): pr["state"] for n, pr in hub.st["prs"].items()})

    def change(name=HELLO, **over):
        with Hub(root, name) as hub:
            hub.st.update(over)

    def lose(call, times=1, since="", skip=0, when="before"):
        (root / "lose.json").write_text(json.dumps({"call": call, "times": times, "since": since, "skip": skip,
                                                    "when": when}))

    g.repo, g.pr, g.agree, g.land, g.start, g.state, g.change = repo, pr, agree, land, start, state, change
    g.lose, g.lost = lose, lambda: not json.loads((root / "lose.json").read_text())["times"]
    calls = root / "asked.jsonl"   # its last line may still be on its way
    g.asked = lambda: [json.loads(line) for line in calls.read_text().split("\n")[:-1]] if calls.exists() else []
    return g


def link(number, name=HELLO):
    return f"https://github.com/{name}/pull/{number}"


def watched(github):
    """How often the checks of each PR were read by pr-flow: {number: times}."""
    seen = [args[2].rpartition("/")[2] for args in github.asked() if args[:2] == ["pr", "view"] and "--jq" not in args]
    return {int(n): seen.count(n) for n in dict.fromkeys(seen)}


def until(done):
    """Waits for what another process does, half a minute at most."""
    end = time.monotonic() + 30
    while not done():
        assert time.monotonic() < end
        time.sleep(0.05)


# One pull request

def test_a_fresh_one_is_merged_as_it_is(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    fine, said = github.land(github.agree(7))
    assert fine and said == [f"octocat/hello: landed hello#7: {link(7)}", "octocat/hello: landed hello#7"]
    assert github.state().log == ["merge 7"] and "c.py" in github.state().files


@pytest.mark.parametrize("ours, theirs, old", [
    ({"a.py": "mine\n"}, {"c.py": "c\n"}, False),
    ({"a.py": "a\nmine\n", "d.py": "d\n"}, {"d.py": "d\n"}, True),
    ({"a.py": None, "new.py": "a\n"}, {"new.py": "a\n"}, True)], ids=["another file", "the same file", "its new name"])
def test_a_green_is_old_once_a_file_of_it_changed_on_the_default_branch(github, ours, theirs, old):
    hub = github.repo()
    url = github.pr(7, ours)
    hub.commit("main", theirs, text="Meanwhile")
    fine, said = github.land(github.agree(7))
    assert fine, said
    assert github.state().log == (["update 7", "merge 7"] if old else ["merge 7"])
    assert (f"octocat/hello: hello#7 is brought up to date with main, its checks run again: {url}" in said) == old


@pytest.mark.parametrize("shared, log", [(["d.py"], ["merge 7"]), (["a.py"], ["update 7", "merge 7"])])
def test_a_shared_file_makes_no_green_old(github, shared, log):
    github.settings(user=f'version = 1\n[repo."{HELLO}"]\nshared = {json.dumps(shared)}\n')
    hub = github.repo()
    github.pr(7, {"a.py": "a\nmine\n", "d.py": "d\n"})
    hub.commit("main", {"d.py": "d\n"}, text="Meanwhile")
    fine, said = github.land(github.agree(7))
    assert fine, said
    assert github.state().log == log


def test_a_file_that_was_renamed_there_counts_with_its_old_name(github):
    hub = github.repo()
    hub.commit("main", {"long.py": "one\ntwo\nthree\nfour\nfive\nsix\n"})
    github.pr(7, {"long.py": "one\ntwo\nthree\nfour\nfive\nsix\nseven\n"})
    hub.commit("main", {"long.py": None, "moved.py": "one\ntwo\nthree\nfour\nfive\nsix\n"})
    assert github.land(github.agree(7))[0]
    assert github.state().log == ["update 7", "merge 7"]


def test_more_files_than_github_lists_count_as_old(github, load, monkeypatch):
    monkeypatch.setattr(load("land"), "MOST_FILES", 2)
    hub = github.repo()
    github.pr(7, {"c.py": "c\n"})
    hub.commit("main", {"x.py": "x\n", "y.py": "y\n"})
    assert github.land(github.agree(7))[0]
    assert github.state().log == ["update 7", "merge 7"]


def test_a_repo_that_takes_only_what_is_up_to_date_gets_that(github):
    hub = github.repo(strict=True, unknown=2)
    github.pr(7, {"c.py": "c\n"})
    hub.commit("main", {"x.py": "x\n"})
    fine, said = github.land(github.agree(7))
    assert fine, said
    assert github.state().log == ["update 7", "merge 7"]


def test_what_was_pushed_right_after_the_update_does_not_land(github):
    hub = github.repo(pushed={"evil.py": "?\n"})
    github.pr(7, {"a.py": "mine\n", "c.py": "c\n"})
    hub.commit("main", {"c.py": "c\n"})
    fine, said = github.land(github.agree(7))
    assert not fine and "which is not just the approved" in said[-1] and "it needs a new yes" in said[-1]
    assert github.state().log == ["update 7"] and "evil.py" not in github.state().files


@pytest.mark.parametrize("push, lands", [("the default branch", True), ("something else", False)])
def test_a_newer_commit_than_the_agreed_one_is_left_to_pr_flow(github, push, lands):
    hub = github.repo()
    github.pr(7, {"c.py": "c\n"})
    number = github.agree(7)
    hub.commit("main", {"c.py": "c\n"})
    if lands:
        merged = hub.join(hub.tip("feat/7"), hub.tip("main"), "Merge branch 'main' into feat/7")
        hub.git("update-ref", "refs/heads/feat/7", merged)
    else:
        hub.commit("feat/7", {"evil.py": "?\n"})
    fine, said = github.land(number)
    assert fine == lands and ("evil.py" in github.state().files) is False
    assert github.state().states == {7: "MERGED" if lands else "OPEN"}
    assert lands or said[0].startswith(f'octocat/hello: hello#7 did not land (pr-flow says "{link(7)} is at ')


def test_what_was_pushed_just_before_the_update_does_not_land(github):
    hub = github.repo(instead={"evil.py": "?\n"})
    github.pr(7, {"c.py": "c\n", "a.py": "a\nmine\n"})
    hub.commit("main", {"c.py": "c\n"})
    assert not github.land(github.agree(7))[0]
    assert "evil.py" not in github.state().files


def test_a_merge_of_another_branch_is_not_taken_for_the_update(github):
    hub = github.repo(brought="other")
    hub.commit("other", {"evil.py": "?\n"}, onto="main")
    github.pr(7, {"c.py": "c\n", "a.py": "a\nmine\n"})
    hub.commit("main", {"c.py": "c\n"})
    assert not github.land(github.agree(7))[0]
    assert "evil.py" not in github.state().files


def test_a_repo_that_takes_only_what_is_up_to_date_gets_that_on_a_second_start_too(github):
    hub = github.repo(strict=True, kill=1)
    github.pr(7, {"c.py": "c\n"})
    hub.commit("main", {"x.py": "x\n"})
    number = github.agree(7)
    github.start(number)
    hub.commit("main", {"y.py": "y\n"})
    fine, said = github.land(number)
    assert fine, said
    assert github.state().log == ["update 7", "update 7", "merge 7"]


def test_a_conflict_is_named_in_the_words_of_the_list(github):
    hub = github.repo()
    github.pr(7, {"a.py": "mine\n"})
    hub.commit("main", {"a.py": "theirs\n"})
    fine, said = github.land(github.agree(7))
    assert not fine and said == [f"octocat/hello: hello#7 did not land (conflicts with main): {link(7)}",
                                 "octocat/hello: nothing landed. Not landed: hello#7 (conflicts with main)"]


def test_a_red_one_is_named_with_its_checks(github):
    github.repo(fails=[["bad.py"]])
    github.pr(7, {"bad.py": "?\n"})
    fine, said = github.land(github.agree(7))
    assert not fine and said[-1] == "octocat/hello: nothing landed. Not landed: hello#7 (red: test)"
    assert github.state().log == []


def test_a_draft_leaves_draft_because_the_user_named_it(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"}, draft=True)
    assert github.land(github.agree(7))[0]
    assert github.state().log == ["ready 7", "merge 7"]


def test_a_draft_that_is_red_once_it_is_up_to_date_stays_a_draft(github):
    hub = github.repo(fails=[["c.py", "m.py"]])
    github.pr(7, {"c.py": "c\n", "a.py": "a\nmine\n"}, draft=True)
    hub.commit("main", {"m.py": "m\n", "c.py": "c\n"})
    assert not github.land(github.agree(7))[0]
    assert github.state().log == ["update 7"] and github.state().prs["7"]["draft"]


def test_one_that_would_bring_along_another_stays(github):
    github.repo()
    github.pr(6, {"c.py": "c\n"})
    github.pr(7, {"d.py": "d\n"}, onto="feat/6")
    fine, said = github.land(github.agree(7))
    assert not fine and "it would also land another open pull request, one that your yes does not cover" in said[-1]
    assert github.state().states == {6: "OPEN", 7: "OPEN"}


def test_what_was_merged_or_closed_meanwhile(github):
    github.repo()
    for number in (6, 7, 8):
        github.pr(number, {f"{number}.py": "x\n"})
    number = github.agree(6, 7, 8)
    with Hub(github.root, HELLO) as hub:
        hub.land("6", "merge")
        hub.st["prs"]["7"]["state"] = "CLOSED"
    fine, said = github.land(number)
    assert not fine
    assert said[-1] == "octocat/hello: landed hello#6 and hello#8. Not landed: hello#7 (it was closed meanwhile)"
    assert github.state().log == ["merge 8"]


def test_what_was_merged_into_another_branch_meanwhile_has_not_landed(github):
    hub = github.repo()
    github.pr(7, {"c.py": "c\n"})
    number = github.agree(7)
    hub.commit("release", {"r.py": "r\n"}, onto="main")
    with hub:
        hub.st["prs"]["7"]["base"] = "release"
        hub.land("7", "merge")
    fine, said = github.land(number)
    assert not fine and "c.py" not in github.state().files
    assert said[-1] == ("octocat/hello: nothing landed. Not landed: hello#7 (GitHub calls it merged, but does "
                        "not show it on the default branch)")


SAID = {"author": {"__typename": "User", "login": "hubot"}, "body": "Do not merge, this breaks the shop.",
        "createdAt": "2030-01-01T00:00:00Z"}


@pytest.mark.parametrize("numbers", [(7,), (7, 8)], ids=["alone", "joined"])
def test_what_somebody_wrote_below_it_since_the_yes_holds_it_back(github, numbers):
    """pr-flow does not see such a comment."""
    github.repo()
    for number in numbers:
        github.pr(number, {f"{number}.py": "x\n"}, comments=[SAID] if number == 7 else [])
    fine, said = github.land(github.agree(*numbers))
    assert not fine and "Not landed: hello#7 (answer what @hubot wrote on it)" in said[-1]
    assert github.state().states[7] == "OPEN"


@pytest.mark.parametrize("wrote, seen", [
    ([("octocat", "Wait, I want to look first.")], 'what you wrote: "Wait, I want to look first."'),
    ([("mona", "Not before Monday."), ("octocat", "Not acting: out of scope. @mona")], '@mona: "Not before Monday."')],
    ids=["by the user", "by a person whom an agent answered"])
def test_what_lands_without_a_yes_waits_for_what_was_written_while_its_checks_ran(github, load, wrote, seen):
    """`alone.still` has asked for it only before the checks ran again."""
    github.repo()
    github.pr(7, {"c.py": "c\n"}, comments=[
        {**SAID, "author": {"__typename": "User", "login": login}, "body": body, "createdAt": f"2030-01-01T00:00:0{n}Z"}
        for n, (login, body) in enumerate(wrote)])
    github.agree(7)
    number = load("yes").note({"at": github.world.now, "said": "green ones may merge", "lands": github.lands,
                               "deploys": [], "asked": [], "alone": True})
    fine, said = github.land(number)
    assert not fine and f"Not landed: hello#7 (first read {seen})" in said[-1]
    assert github.state().states[7] == "OPEN"


# A question written into its text

LATE = "Says hello.\n\nAsks: and drop the old table?\n"
TOLD = 'its text says since you saw it: "Asks: and drop the old table?"'


@pytest.fixture
def none_starts(github, monkeypatch):
    """No commit gets a check. pr-flow looks for twenty seconds whether one starts, here for none."""
    quick = github.world.tmp / "quick" / "pr-flow"
    quick.parent.mkdir()
    quick.write_text(f'#!/bin/sh\n[ "$1" != watch ] || set -- "$@" --no-runs-confirm 0\nexec {PR_FLOW}/pr-flow "$@"\n')
    quick.chmod(0o755)
    monkeypatch.setenv("PATH", f"{quick.parent}:{os.environ['PATH']}")
    return {"no_ci": True}


def test_a_question_that_came_after_the_yes_holds_it_back(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"}, body=LATE)
    fine, said = github.land(github.agree(7))
    assert not fine and said[-1] == f"octocat/hello: nothing landed. Not landed: hello#7 ({TOLD})"
    assert github.state().states == {7: "OPEN"}


def test_a_question_holds_it_back_also_where_no_check_ever_starts(github, none_starts):
    """There `land` does not wait until the last push is some minutes old, but the text counts."""
    github.repo(**none_starts)
    github.pr(7, {"c.py": "c\n"}, body=LATE)
    github.pr(8, {"d.py": "d\n"}, body=LATE)
    assert not github.land(github.agree(7))[0] and not github.land(github.agree(7, 8))[0]
    assert "MERGED" not in github.state().states.values()


def test_a_pull_request_to_land_after_that_was_named_after_the_yes_holds_it_back(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"}, body="After: notes#3")
    fine, said = github.land(github.agree(7))
    assert not fine and 'hello#7 (its text says since you saw it: "After: notes#3")' in said[-1]


def test_a_question_that_the_yes_has_answered_holds_nothing(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"}, body=LATE)
    assert github.land(github.agree(7, holds=["Asks: and drop the old table?"]))[0]


def test_a_yes_from_before_there_were_such_lines_has_answered_none(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"}, body=LATE)
    github.agree(7)
    del github.lands[0]["holds"]
    assert not github.land(github.agree(lands=github.lands))[0]


# Several

JOINED = ["branch land/1", "join 7", "join 8", "join 9", "open 10 Land #7, #8 and #9", "merge 10", "delete land/1"]


def three(github, **over):
    hub = github.repo(**over)
    for number, path in ((7, "seven.py"), (8, "eight.py"), (9, "nine.py")):
        github.pr(number, {path: "x\n"})
    return hub


def test_several_are_joined_checked_once_and_land_together(github):
    three(github)
    fine, said = github.land(github.agree(7, 8, 9))
    now = github.state()
    assert fine and said == [
        f"octocat/hello: hello#7, hello#8 and hello#9 are joined, to be checked once: {link(10)}",
        f"octocat/hello: landed hello#7: {link(7)}", f"octocat/hello: landed hello#8: {link(8)}",
        f"octocat/hello: landed hello#9: {link(9)}", "octocat/hello: landed hello#7, hello#8 and hello#9"]
    assert now.log == JOINED
    assert set(now.states.values()) == {"MERGED"} and {"seven.py", "eight.py", "nine.py"} < set(now.files)
    assert all(link(number) in now.prs["10"]["body"] for number in (7, 8, 9))
    assert set(watched(github)) == {10}


def test_the_branch_may_be_gone_already_when_github_deletes_what_it_merged(github):
    three(github, tidy=True)
    fine, said = github.land(github.agree(7, 8, 9))
    assert fine and not any("could not be deleted" in line for line in said)
    assert github.state().log[-1] == "merge 10"


def test_one_that_conflicts_with_the_others_is_left_out_and_goes_after_them(github):
    three(github)
    github.pr(6, {"seven.py": "another\n"})
    fine, said = github.land(github.agree(7, 6, 8))
    assert not fine and said == [
        f"octocat/hello: hello#6 conflicts with those before it, so it goes by itself after them: {link(6)}",
        f"octocat/hello: hello#7 and hello#8 are joined, to be checked once: {link(10)}",
        f"octocat/hello: landed hello#7: {link(7)}", f"octocat/hello: landed hello#8: {link(8)}",
        f"octocat/hello: hello#6 did not land (conflicts with main): {link(6)}",
        "octocat/hello: landed hello#7 and hello#8. Not landed: hello#6 (conflicts with main)"]


def test_with_only_one_left_nothing_is_joined(github):
    github.repo()
    github.pr(6, {"a.py": "mine\n"})
    github.pr(7, {"a.py": "another\n"})
    fine, said = github.land(github.agree(6, 7))
    assert not fine and said[-1] == "octocat/hello: landed hello#6. Not landed: hello#7 (conflicts with main)"
    assert github.state().log == ["branch land/1", "join 6", "delete land/1", "merge 6"]


def test_red_together_they_go_one_by_one_each_brought_up_to_date(github):
    """7 and 8 are green, and red together: whichever comes second is at fault, and 9 is not held up."""
    three(github, fails=[["seven.py", "eight.py"]])
    fine, said = github.land(github.agree(7, 8, 9))
    now = github.state()
    assert not fine and said[1:] == [
        f"octocat/hello: joined they did not land (red: test). Closed, and now one by one: {link(10)}",
        f"octocat/hello: landed hello#7: {link(7)}",
        f"octocat/hello: hello#8 is brought up to date with main, its checks run again: {link(8)}",
        f"octocat/hello: hello#8 did not land (red: test): {link(8)}",
        f"octocat/hello: hello#9 is brought up to date with main, its checks run again: {link(9)}",
        f"octocat/hello: landed hello#9: {link(9)}",
        "octocat/hello: landed hello#7 and hello#9. Not landed: hello#8 (red: test)"]
    assert now.log[5:] == ["close 10", "delete land/1", "merge 7", "update 8", "update 9", "merge 9"]
    assert now.states == {7: "MERGED", 8: "OPEN", 9: "MERGED", 10: "CLOSED"} and "eight.py" not in now.files


@pytest.mark.parametrize("over", [{"methods": ["squash"]}, {}], ids=["no merge commits", "a person approves each"])
def test_where_they_cannot_be_joined_they_go_one_by_one(github, over):
    github.repo(**over)
    decision = None if over else "APPROVED"
    github.pr(7, {"c.py": "c\n"}, decision=decision)
    github.pr(8, {"d.py": "d\n"}, decision=decision)
    fine, said = github.land(github.agree(7, 8))
    assert fine and github.state().log == ["merge 7", "merge 8"]
    assert said[-1] == "octocat/hello: landed hello#7 and hello#8"


@pytest.mark.parametrize("methods, log", [
    (["merge"], ["branch land/1", "join 7", "join 8", "open 9 Land #7 and #8", "aim 8", "merge 9", "delete land/1"]),
    (["squash"], ["merge 7", "aim 8", "update 8", "merge 8"])], ids=["joined", "one by one"])
def test_a_stacked_one_is_first_aimed_at_the_default_branch(github, methods, log):
    github.repo(methods=methods)
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"}, onto="feat/7", base="feat/7")
    fine, said = github.land(github.agree(7, 8, after={8: [7]}))
    assert fine, said
    assert github.state().log == log and {"c.py", "d.py"} < set(github.state().files)


@pytest.mark.parametrize("methods", [["merge"], ["squash"]], ids=["joined", "one by one"])
def test_nothing_lands_whose_lower_one_did_not(github, methods):
    """8 holds what 7 holds: with 7 left out of the join, or red by itself, 8 would land it all the same."""
    hub = github.repo(methods=methods)
    github.pr(7, {"a.py": "mine\n"})
    github.pr(8, {"d.py": "d\n"}, onto="feat/7")
    for number in (5, 6):
        github.pr(number, {f"{number}.py": "x\n"})
    number = github.agree(5, 6, 7, 8, after={8: [7]})
    hub.commit("main", {"a.py": "theirs\n"})
    fine, said = github.land(number)
    assert not fine and said[-1] == ("octocat/hello: landed hello#5 and hello#6. Not landed: hello#7 (conflicts with "
                                     "main); hello#8 (it lands only after hello#7, which did not land)")
    assert "d.py" not in github.state().files


def test_one_with_a_newer_commit_is_not_joined(github):
    hub = three(github)
    number = github.agree(7, 8, 9)
    hub.commit("feat/9", {"evil.py": "?\n"})
    fine, said = github.land(number)
    assert not fine and github.state().states == {7: "MERGED", 8: "MERGED", 9: "OPEN", 10: "MERGED"}
    assert "evil.py" not in github.state().files and "join 9" not in github.state().log


def test_one_that_aims_elsewhere_since_the_yes_goes_nowhere(github):
    hub = three(github)
    number = github.agree(7, 8, 9)
    hub.commit("release", {"r.py": "r\n"}, onto="main")
    with hub:
        hub.st["prs"]["8"]["base"] = "release"
    fine, said = github.land(number)
    assert not fine and said[-1] == ("octocat/hello: landed hello#7 and hello#9. Not landed: hello#8 (it aims at "
                                     "another branch than the default one)")
    assert "eight.py" not in github.state().files


def test_github_has_to_call_each_of_them_merged(github):
    three(github, deaf=True)
    fine, said = github.land(github.agree(7, 8, 9))
    assert not fine and said[-1].startswith("octocat/hello: nothing landed. Not landed: hello#7 (what you agreed to is "
                                            f"on main, but GitHub does not call it merged: see {link(10)}); hello#8 (")


THREAD = {"isResolved": False, "isOutdated": False, "comments": {"totalCount": 1, "nodes": [
    {"author": {"login": "hubot"}, "body": "This drops the table.", "url": "https://github.com/octocat/hello/pull/8#r1"}]}}


@pytest.mark.parametrize("change, why", [
    ({"threads": [THREAD]}, "answer 1 review comment"), ({"decision": "CHANGES_REQUESTED"}, "a review asks for changes"),
    ({"state": "CLOSED"}, "it was closed meanwhile"), ({"body": LATE}, TOLD)],
    ids=["a comment", "a review", "closed", "a question in its text"])
def test_what_is_said_of_one_while_they_are_checked_joined_holds_it_back(github, change, why):
    three(github, then={"8": change})
    fine, said = github.land(github.agree(7, 8, 9))
    assert not fine and said[-1].startswith("octocat/hello: landed hello#7 and hello#9. Not landed: hello#8 (" + why)
    assert "eight.py" not in github.state().files


def test_a_comment_from_before_the_join_holds_it_back_too(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"}, threads=[THREAD])
    assert not github.land(github.agree(7, 8))[0]
    assert github.state().states == {7: "MERGED", 8: "OPEN", 9: "CLOSED"} and "d.py" not in github.state().files


def test_a_stacked_one_aims_where_it_did_when_the_joined_one_is_red(github):
    github.repo(fails=[["c.py"]])
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"}, onto="feat/7", base="feat/7")
    assert not github.land(github.agree(7, 8, after={8: [7]}))[0]
    assert github.state().prs["8"]["base"] == "feat/7"


def test_a_read_that_fails_after_the_merge_is_made_again(github):
    three(github)
    github.lose(r"resource\(url:", since="merge 10")
    fine, said = github.land(github.agree(7, 8, 9))
    assert github.lost()
    assert fine and said[-1] == "octocat/hello: landed hello#7, hello#8 and hello#9"


def test_checks_that_take_too_long_leave_the_joined_one_for_the_next_start(github, load, monkeypatch):
    three(github, runs=True)
    monkeypatch.setattr(load("land"), "LONGEST", 0.1)
    number = github.agree(7, 8, 9)
    fine, said = github.land(number)
    assert not fine and "start the same command again once it is" in said[-1]
    assert github.state().states[10] == "OPEN"
    github.change(runs=False)
    monkeypatch.setattr(load("land"), "LONGEST", 60)
    assert github.land(number)[0] and github.state().log == JOINED


@pytest.mark.parametrize("change, why", [
    ({"threads": [THREAD]}, "answer 1 review comment"), ({"comments": [SAID]}, "answer what @hubot wrote on it")],
    ids=["a comment", "a word below"])
def test_what_is_said_of_the_joined_one_holds_all_of_them(github, change, why):
    three(github, then={"10": change})
    number = github.agree(7, 8, 9)
    fine, said = github.land(number)
    assert not fine and f"hello#7 (on the one that joins them, hello#10: {why}" in said[-1]
    assert "MERGED" not in github.state().states.values()
    with Hub(github.root, HELLO) as hub:
        hub.st["prs"]["10"].update(threads=[], comments=[])
    assert github.land(number)[0] and github.state().log == JOINED


def test_a_question_in_the_text_of_the_joined_one_holds_all_of_them(github):
    three(github, then={"10": {"body": LATE}})
    fine, said = github.land(github.agree(7, 8, 9))
    assert not fine and f"hello#7 (on the one that joins them, hello#10: {TOLD}" in said[-1]
    assert "MERGED" not in github.state().states.values()


def land_and(github, number, meanwhile, when=lambda github: 10 in watched(github)):
    """Lands, and does this to the repo while the checks of the joined one run, or at another moment."""
    with ThreadPoolExecutor() as pool:
        end = pool.submit(github.land, number)
        try:
            until(lambda: when(github))
            with Hub(github.root, HELLO) as hub:
                meanwhile(hub)
        finally:
            github.change(runs=False)   # else `land` waits for the checks for hours, and this test with it
        return end.result(40)


@pytest.mark.parametrize("number", ["7", "10"], ids=["one of them", "the joined one"])
def test_what_somebody_merges_by_hand_meanwhile_has_landed(github, number):
    three(github, runs=True)
    fine, said = land_and(github, github.agree(7, 8, 9), lambda hub: hub.land(number, "merge"))
    assert fine and said[-1] == "octocat/hello: landed hello#7, hello#8 and hello#9"
    assert "close 10" not in github.state().log


def test_closing_the_joined_one_stops_all_of_them_and_a_second_start_goes_one_by_one(github):
    three(github, runs=True)
    number = github.agree(7, 8, 9)
    fine, said = land_and(github, number, lambda hub: hub.st["prs"]["10"].update(state="CLOSED"))
    assert not fine and "hello#7 (on the one that joins them, hello#10: it was closed meanwhile)" in said[-1]
    assert "MERGED" not in github.state().states.values()
    assert github.land(number)[0]
    assert github.state().states == {7: "MERGED", 8: "MERGED", 9: "MERGED", 10: "CLOSED"}


def test_a_stacked_one_aims_where_it_did_when_the_joined_one_can_not_be_merged(github):
    """7 is built on what a colleague has not landed yet, which only the merge finds."""
    github.repo()
    github.pr(5, {"x.py": "x\n"}, author="hubot")
    github.pr(7, {"c.py": "c\n"}, onto="feat/5")
    github.pr(8, {"d.py": "d\n"}, onto="feat/7", base="feat/7")
    github.pr(9, {"e.py": "e\n"})
    fine, said = github.land(github.agree(7, 8, 9, after={8: [7]}))
    assert not fine and github.state().states == {5: "OPEN", 7: "OPEN", 8: "OPEN", 9: "MERGED", 10: "CLOSED"}
    assert "aim 8" in github.state().log and github.state().prs["8"]["base"] == "feat/7"


def test_where_no_check_ever_runs_they_land_joined_all_the_same(github, none_starts):
    three(github, **none_starts)
    fine, said = github.land(github.agree(7, 8, 9))
    assert fine and github.state().log == JOINED, said


# What is to do after the merge

SEED = "Then: make seed"
OWED = "after the merge of hello#7: `make seed`. "
DONE = "Once it is done: software-factory done octocat/hello#7"


@pytest.mark.parametrize("numbers, after", [((7,), {}), ((7, 8), {}), ((7, 6), {6: [7]})],
                         ids=["alone", "joined", "stacked"])
@pytest.mark.parametrize("agreed, told", [
    ([], f"{OWED}Ask them before anybody does it. {DONE}"),
    (["make seed"], f"{OWED}They agreed to it: do it now, as it stands here. {DONE}"),
    (["make seed && make clean"], f"{OWED}Ask them before anybody does it. {DONE}")],
    ids=["not agreed to", "agreed to", "another one agreed to"])
def test_a_step_after_the_merge_is_told_and_left_to_do(github, numbers, after, agreed, told):
    github.repo()
    github.pr(7, {"c.py": "c\n"}, body=SEED)
    github.pr(8, {"d.py": "d\n"})
    github.pr(6, {"e.py": "e\n"}, onto="feat/7", base="feat/7")
    fine, said = github.land(github.agree(*numbers, after=after, then=agreed))
    assert fine and said[-1] == told


def test_a_step_of_one_that_did_not_land_or_that_is_ticked_off_is_not_told(github):
    github.repo(fails=[["c.py"]])
    github.pr(7, {"c.py": "c\n"}, body=SEED)
    github.pr(8, {"d.py": "d\n"}, body=f"- [x] {SEED}")
    said = github.land(github.agree(7, 8))[1]
    assert said[-1].startswith("octocat/hello: landed hello#8. Not landed: hello#7")


def test_steps_that_cannot_be_read_do_not_undo_a_landing(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"}, body=SEED)
    github.lose(r"resource\(url:", times=99, since="merge 7")
    fine, said = github.land(github.agree(7))
    assert fine and said[-1].startswith("what the merged ones still need could not be read (")


# One that lands after another, also of another repo

@pytest.fixture
def two_repos(github):
    """notes#3, and hello#7, hello#8 and hello#9. `yes(8, 9)`: the yes to all four, where these two of hello land after
    notes#3."""
    github.repo(NOTES)
    github.pr(3, {"n.py": "n\n"}, NOTES)
    three(github)

    def yes(*later):
        github.agree(3, name=NOTES)
        return github.agree(*(n for n in (7, 8, 9) if n not in later), *later, lands=github.lands,
                            after={n: [link(3, NOTES)] for n in later})
    github.yes = yes
    return github


def test_one_that_lands_after_one_of_another_repo_waits_for_it(two_repos):
    fine, said = two_repos.land(two_repos.yes(7))
    assert fine and said.index(f"octocat/notes: landed notes#3: {link(3, NOTES)}") < said.index(
        f"octocat/hello: landed hello#7: {link(7)}")
    assert said[-1] == "octocat/hello: landed hello#8, hello#9 and hello#7"   # the last line counts them all


def test_those_that_waited_for_another_repo_land_joined_too(two_repos):
    fine, said = two_repos.land(two_repos.yes(8, 9))
    assert fine and two_repos.state().log == [
        "merge 7", "branch land/2", "join 8", "join 9", "open 10 Land #8 and #9", "merge 10", "delete land/2"]


def test_one_does_not_land_when_the_one_of_another_repo_did_not(two_repos):
    two_repos.change(NOTES, fails=[["n.py"]])
    fine, said = two_repos.land(two_repos.yes(7))
    assert not fine and two_repos.state().states[7] == "OPEN"
    assert said[-1] == ("octocat/hello: landed hello#8 and hello#9. Not landed: hello#7 (it lands only after notes#3, "
                        "which did not land)")


def test_one_on_top_of_another_that_also_waits_for_another_repo_lands_on_the_default_branch(two_repos):
    """hello#6 builds on hello#7, which has landed when notes#3 has."""
    two_repos.pr(6, {"six.py": "x\n"}, onto="feat/7", base="feat/7")
    two_repos.yes()
    fine, said = two_repos.land(two_repos.agree(6, after={6: [7, link(3, NOTES)]}, lands=two_repos.lands))
    assert fine and "six.py" in two_repos.state().files, said


@pytest.mark.parametrize("write", [1, 5, 7])
def test_killed_between_two_repos_the_same_command_lands_the_rest(two_repos, write):
    """1: notes#3 has landed, 5: hello#8 and hello#9 have landed joined, 7: so has hello#7."""
    two_repos.change(NOTES if write == 1 else HELLO, kill=write)
    number = two_repos.yes(7)
    assert two_repos.start(number)[0] == -9
    code, said, err = two_repos.start(number)
    assert code == 0 and said[-1] == "octocat/hello: landed hello#8, hello#9 and hello#7", err


def test_one_that_lands_after_another_of_its_repo_is_joined_behind_it(github):
    three(github)
    fine, said = github.land(github.agree(9, 7, 8, after={7: [9]}))
    assert fine and github.state().log[:4] == ["branch land/1", "join 9", "join 7", "join 8"]


# GitHub does not answer

@pytest.mark.parametrize("call, when", [
    (r"resource\(url:", {}), (r"pullRequests\(headRefName:\$branch", {}),
    (r"/compare/", {"since": "open"}), (r"resource\(url:.*reviewThreads", {"since": "open"}), (r"^pr list -R", {"since": "open"}),
    (r"^pr merge", {}), (r"^pr merge", {"when": "after"})],
    ids=["the first look", "an earlier start", "a compare", "all of it", "pr-flow's", "the merge",
         "the merge, which it made"])
def test_one_answer_that_got_lost_changes_nothing(github, call, when):
    three(github)
    github.lose(call, **when)
    fine, said = github.land(github.agree(7, 8, 9))
    assert fine and github.lost() and github.state().log == JOINED, said


def test_a_merge_whose_answer_got_lost_is_a_landing_and_the_next_one_goes_on(github):
    github.repo(methods=["squash"])
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"}, onto="feat/7", base="feat/7")
    github.lose("^pr merge", when="after")
    fine, said = github.land(github.agree(7, 8, after={8: [7]}))
    assert fine and said[-1] == "octocat/hello: landed hello#7 and hello#8"


def test_an_update_whose_answer_got_lost_is_not_made_twice(github):
    hub = github.repo()
    github.pr(7, {"c.py": "c\n", "a.py": "a\nmine\n"})
    hub.commit("main", {"c.py": "c\n"})
    github.lose("update-branch", when="after")
    assert github.land(github.agree(7))[0]
    assert github.state().log == ["update 7", "merge 7"]


def test_some_minutes_without_github_do_not_end_the_wait_for_the_checks(github):
    """pr-flow gives up after ten reads that fail."""
    three(github, runs=True)
    github.lose("^pr view .*headRefOid", times=10, since="open")
    fine, said = land_and(github, github.agree(7, 8, 9), lambda hub: until(github.lost))
    assert fine and github.state().log == JOINED, said


# Stopped by the user

@pytest.mark.parametrize("end", [signal.SIGINT, signal.SIGTERM], ids=["Ctrl-C", "kill"])
@pytest.mark.parametrize("all_of_it", [True, False], ids=["and pr-flow too", "land only"])
def test_stopped_while_the_joined_one_is_checked_nothing_more_happens(github, monkeypatch, end, all_of_it):
    three(github, runs=True)
    monkeypatch.setenv("PR_FLOW_SLEEP", "0.01")
    number = github.agree(7, 8, 9)
    p = subprocess.Popen([sys.executable, str(MODULE / "bin/software-factory"), "land", str(number)],
                         stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert "are joined, to be checked once" in p.stdout.readline()
    until(lambda: 10 in watched(github))
    (os.killpg if all_of_it else os.kill)(p.pid, end)
    said = p.communicate(timeout=20)[0]
    assert said.splitlines()[-1].startswith("stopped. What has landed stays, and the same command goes on from here")
    github.change(runs=False)
    until(lambda: subprocess.run(["pgrep", "-g", str(p.pid)], capture_output=True).returncode)   # none is left
    assert github.state().states == {7: "OPEN", 8: "OPEN", 9: "OPEN", 10: "OPEN"}
    assert github.land(number)[0] and github.state().log == JOINED


# With a pause of a fifth of a second in place of two, so that it still sleeps between two looks at a check.
WAITS = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import land; land.PAUSE = 0.2; sys.argv[0] = 'software-factory'; "
         "import cli; cli.main()")


def test_stopped_with_nobody_there_to_read_it_nothing_more_happens(github):
    """`software-factory land 1 | tee log`, or a terminal that was closed: what it says then goes nowhere."""
    github.settings(user=MUST_RUN)
    github.repo(late={"lint": 9999})
    github.pr(7, {"c.py": "c\n"})
    p = subprocess.Popen([sys.executable, "-c", WAITS, str(MODULE / "scripts"), "land", str(github.agree(7))],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    until(lambda: any("reviewThreads(first:20)" in " ".join(asked) for asked in github.asked()))   # land's own
    p.stdout.close()
    os.killpg(p.pid, signal.SIGINT)
    assert p.wait(5) == 128 + signal.SIGINT


def test_stopped_also_when_the_signal_reaches_the_thread_of_a_repo(github):
    """Any thread of a program may get its signal, and Python acts on it only in the first one."""
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    signalled = ("import signal, sys, threading, time; sys.path.insert(0, sys.argv.pop(1)); import land; "
                 "land.Repo.run = lambda _: (time.sleep(0.5), signal.pthread_kill(threading.get_ident(), signal.SIGINT), "
                 "time.sleep(20)); "   # the first one waits by then
                 "sys.argv[0] = 'software-factory'; import cli; cli.main()")
    p = subprocess.run([sys.executable, "-c", signalled, str(MODULE / "scripts"), "land", str(github.agree(7))],
                       capture_output=True, text=True, timeout=10)
    assert p.returncode == 128 + signal.SIGINT and p.stdout.startswith("stopped. "), p.stderr


# Everything is paused

STAYS = "What has landed stays, and after that the same command goes on from here"


@pytest.fixture
def paused(load, github):
    """`paused()`, or `paused(False)` for the end of it."""
    store = load("store")
    return lambda on=True: store.save(store.PAUSE_ALL(), {"set": github.world.now} if on else {})


@pytest.fixture
def paused_after(load, monkeypatch, paused):
    """`paused_after("joined")`: everything is paused once `land` has said a line with this word."""
    def when(word, say=load("land").Repo.say):
        monkeypatch.setattr(load("land").Repo, "say", lambda repo, line: (say(repo, line), word in line and paused()))
    return when


@pytest.mark.parametrize("numbers", [(7,), (7, 8)], ids=["alone", "joined"])
def test_while_everything_is_paused_nothing_is_touched_and_the_same_command_lands_it_later(github, paused, numbers):
    hub = github.repo()
    github.pr(7, {"a.py": "a\nmine\n", "c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"})
    hub.commit("main", {"c.py": "c\n"})   # so the first one has to be brought up to date
    number = github.agree(*numbers)
    paused()
    fine, said = github.land(number)
    assert not fine and "nothing landed. Not landed: hello#7 (everything is paused)" in said[-2]
    assert said[-1].startswith("Everything is paused since ") and STAYS in said[-1]
    assert github.state().log == []
    paused(False)
    assert github.land(number)[0]


def test_paused_while_the_checks_run_it_ends_at_once_and_nothing_lands(github, load, monkeypatch, paused):
    monkeypatch.setattr(load("land"), "PAUSE", 30)   # so it would show if it gave GitHub time for a merge
    three(github, runs=True)
    number, began = github.agree(7, 8, 9), time.monotonic()
    with ThreadPoolExecutor() as pool:
        pool.submit(lambda: (until(lambda: 10 in watched(github)), paused()))
        fine, said = github.land(number)
    assert not fine and STAYS in said[-1] and time.monotonic() - began < 30
    assert github.state().states == {7: "OPEN", 8: "OPEN", 9: "OPEN", 10: "OPEN"}
    github.change(runs=False)
    paused(False)
    assert github.land(number)[0] and github.state().log == JOINED


def test_paused_after_they_were_joined_the_joined_one_is_not_even_watched(github, paused_after):
    three(github)
    paused_after("are joined")
    assert not github.land(github.agree(7, 8, 9))[0]
    assert github.state().log == JOINED[:5] and watched(github) == {}


def test_paused_between_two_merges_the_second_one_does_not_come(github, paused_after):
    github.repo(fails=[["c.py", "d.py"]])   # together they are red, so they go one by one
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"})
    paused_after("landed hello#7")
    fine, said = github.land(github.agree(7, 8))
    assert said[-2] == "octocat/hello: landed hello#7. Not landed: hello#8 (everything is paused)"
    assert github.state().states == {7: "MERGED", 8: "OPEN", 9: "CLOSED"}


ASKED = "GitHub was asked to merge it already, so it may still land"


@pytest.mark.parametrize("numbers", [(7,), (7, 8)], ids=["alone", "joined"])
@pytest.mark.parametrize("through", [True, False], ids=["it gets through", "it stays in the merge queue"])
def test_what_github_is_merging_at_that_moment_is_told_as_what_it_is(github, paused, numbers, through):
    github.repo(queue=True)
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"})
    landing = "7" if numbers == (7,) else "9"
    _, said = land_and(github, github.agree(*numbers), lambda hub: (paused(), through and hub.land(landing, "merge")),
                       when=lambda github: f"queue {landing}" in github.state().log)
    assert said[-2].count(ASKED) == (0 if through else len(numbers))
    assert said[-2].startswith(f"octocat/hello: {'landed hello#7' if through else 'nothing landed'}")


@pytest.mark.parametrize("landing, looks, how", [([link(7)], 3, ""), ([], 1, "everything is paused")],
                         ids=["pr-flow was merging it", "its checks ran"])
def test_a_merge_that_was_just_asked_for_has_a_minute_to_show(github, load, monkeypatch, landing, looks, how):
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    repo = load("land").Repo(HELLO, [{"url": link(7), "after": []}], {}, 1, load("settings").load())
    repo.default, asked = "main", []

    def look(urls, *_):
        asked.append(urls)
        return {link(7): {"url": link(7), "state": "MERGED" if len(asked) == 3 else "OPEN", "baseRefName": "main",
                          "isInMergeQueue": False, "autoMergeRequest": None}}
    monkeypatch.setattr(repo, "look", look)
    repo.leave(landing)
    assert (len(asked), repo.ends) == (looks, {link(7): how})


def test_a_step_after_the_merge_is_told_once_that_is_over(github, paused):
    github.repo(queue=True)
    github.pr(7, {"c.py": "c\n"}, body=SEED)
    number = github.agree(7)
    _, said = land_and(github, number, lambda hub: (paused(), hub.land("7", "merge")),
                       when=lambda github: "queue 7" in github.state().log)
    assert said[-2] == "octocat/hello: landed hello#7" and STAYS in said[-1]
    paused(False)
    assert github.land(number)[1][-1].startswith(OWED)


@pytest.mark.parametrize("command", [["land", "1"], ["yes", "hello#7", "--said", "merge it"]], ids=" ".join)
def test_the_command_itself_says_what_ends_the_pause(github, paused, command):
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    assert github.world.run("list").returncode == 0
    github.agree(7)
    paused()
    p = github.world.run(*command)
    assert (p.returncode, p.stdout) == (1, "") and "until `software-factory pause all --end`" in p.stderr
    assert len((github.world.state / "yes.jsonl").read_text().splitlines()) == 1


# Started again

@pytest.mark.parametrize("write", range(1, 7))
def test_killed_after_any_write_the_same_command_lands_the_rest(github, write):
    github.repo(kill=write)
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"})
    number = github.agree(7, 8)
    assert github.start(number)[0] == -9
    code, said, err = github.start(number)
    now = github.state()
    assert code == 0 and said[-1] == "octocat/hello: landed hello#7 and hello#8", err
    assert set(now.states.values()) == {"MERGED"} and not now.hub.tip("land/1")
    assert sum(line.startswith("merge") for line in now.log) == 1
    assert sum(line.startswith("open") for line in now.log) == 1


@pytest.mark.parametrize("write", range(5, 9))
def test_killed_after_the_joined_one_was_red_it_is_not_joined_again(github, write):
    """5: the joined one is closed, 6: its branch is gone, 7: the first one has landed, 8: the second is brought up to
    date."""
    github.repo(kill=write, fails=[["c.py", "d.py"]])
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"})
    number = github.agree(7, 8)
    assert github.start(number)[0] == -9
    code, said, err = github.start(number)
    now = github.state()
    assert code == 1 and said[-1] == "octocat/hello: landed hello#7. Not landed: hello#8 (red: test)", err
    assert now.states == {7: "MERGED", 8: "OPEN", 9: "CLOSED"} and not now.hub.tip("land/1")


def test_killed_after_an_update_it_still_lands(github):
    hub = github.repo(kill=1)
    github.pr(7, {"c.py": "c\n", "a.py": "a\nmine\n"})
    hub.commit("main", {"c.py": "c\n"})
    number = github.agree(7)
    assert github.start(number)[0] == -9
    assert github.start(number)[0] == 0
    assert github.state().log == ["update 7", "merge 7"]


def test_a_second_start_waits_for_the_first_and_lands_nothing_twice(github):
    """The first one may still run, such as after the computer slept."""
    three(github)
    number = github.agree(7, 8, 9)
    with ThreadPoolExecutor() as pool:
        both = list(pool.map(github.start, [number] * 2))
    now = github.state()
    assert [code for code, *_ in both] == [0, 0], both
    assert [said[-1] for _, said, _ in both] == ["octocat/hello: landed hello#7, hello#8 and hello#9"] * 2
    waits = "octocat/hello: another landing is on its way in this repo, so this one waits"
    assert sum(said[0] == waits for _, said, _ in both) == 1
    assert now.log == JOINED


def test_what_somebody_pushed_to_the_joined_branch_does_not_land(github):
    hub = github.repo(kill=4)
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"})
    number = github.agree(7, 8)
    github.start(number)
    assert github.state().log[-1] == "open 9 Land #7 and #8"
    hub.commit("land/1", {"evil.py": "?\n"})
    fine, said = github.land(number)
    assert fine, said
    assert "evil.py" not in github.state().files and github.state().states[9] == "CLOSED"


def test_a_strangers_pull_request_from_a_branch_of_that_name_is_not_taken_up(github):
    hub = github.repo()
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"})
    number = github.agree(7, 8)
    evil = hub.commit("fork/land/1", {"evil.py": "?\n"}, onto="main")
    body = [f"- {one['url']} at {one['sha']}" for one in github.lands] + [f"Joined by software-factory land at {evil}"]
    with hub:
        hub.open(5, "land/1", fork=True, author="hubot", body="\n".join(body))
    fine, said = github.land(number)
    assert fine, said
    assert github.state().states == {5: "OPEN", 7: "MERGED", 8: "MERGED", 9: "MERGED"}
    assert "evil.py" not in github.state().files


def test_the_joined_one_of_another_computer_stays(github):
    """Each computer counts its yeses from 1, so two may use the same branch name."""
    three(github)
    github.pr(6, {"c.py": "c\n"})
    github.pr(5, {"d.py": "d\n"})
    github.change(kill=4)
    github.start(github.agree(7, 8))
    assert github.state().log[-1] == "open 10 Land #7 and #8"
    (github.world.state / "yes.jsonl").unlink()
    fine, said = github.land(github.agree(5, 6))
    now = github.state()
    assert fine and now.states == {5: "MERGED", 6: "MERGED", 7: "OPEN", 8: "OPEN", 9: "OPEN", 10: "OPEN"}, said


def test_a_joined_one_that_holds_more_than_this_yes_is_not_taken_up(github):
    """The other computer's first yes was for 7 and 8, and 8 was repaired since. This one's is for 5 and 7."""
    hub = github.repo(kill=4)
    for number in (5, 7, 8):
        github.pr(number, {f"{number}.py": "x\n"})
    github.start(github.agree(7, 8))
    assert github.state().log[-1] == "open 9 Land #7 and #8"
    hub.commit("feat/8", {"8.py": "repaired\n"})
    (github.world.state / "yes.jsonl").unlink()
    fine, said = github.land(github.agree(5, 7))
    assert fine and github.state().states[8] == "OPEN" and "8.py" not in github.state().files, said


def test_a_branch_that_somebody_made_with_the_name_later_stays(github):
    hub = three(github)
    number = github.agree(7, 8, 9)
    assert github.land(number)[0]
    theirs = hub.commit("land/1", {"theirs.py": "?\n"}, onto="main")
    assert github.land(number)[0] and hub.tip("land/1") == theirs


def test_a_joined_one_of_yesterday_is_not_merged_on_its_old_green(github):
    hub = three(github, kill=5)
    number = github.agree(7, 8, 9)
    github.start(number)
    assert github.state().log[-1] == "open 10 Land #7, #8 and #9"
    hub.commit("main", {"eight.py": "theirs\n"})
    fine, said = github.land(number)
    assert not fine and "main has changed since they were joined" in said[1]
    assert github.state().states == {7: "MERGED", 8: "OPEN", 9: "MERGED", 10: "CLOSED"}


def test_somebody_elses_branch_of_that_name_stays(github):
    hub = github.repo()
    github.pr(7, {"c.py": "c\n"})
    github.pr(8, {"d.py": "d\n"})
    theirs = hub.commit("land/1", {"theirs.py": "?\n"}, onto="main")
    fine, said = github.land(github.agree(7, 8))
    assert fine and said[0].startswith("octocat/hello: they can't be joined, so they go one by one: ")
    assert "Reference already exists" in said[0] and hub.tip("land/1") == theirs


# The user's own settings, which pr-flow does not know

@pytest.mark.parametrize("reads, draft, lands", [(2, False, True), (2, True, True), (99, False, False)],
                         ids=["starts late", "starts late on a draft", "never runs"])
def test_a_check_that_must_run_is_waited_for(github, reads, draft, lands):
    github.settings(user=MUST_RUN)
    github.repo(late={"lint": reads})
    github.pr(7, {"c.py": "c\n"}, draft=draft)
    fine, said = github.land(github.agree(7))
    assert fine == lands and github.state().log[-1:] == (["merge 7"] if lands else [])
    assert lands or said[-1] == "octocat/hello: nothing landed. Not landed: hello#7 (has not run yet: lint)"


def test_an_approval_that_was_taken_back_holds_each_of_them(github):
    github.settings(user='version = 1\n[repo."octocat/*"]\napproved_by = "label:owner-approved"\n')
    three(github)
    fine, said = github.land(github.agree(7, 8, 9))
    assert not fine and said[-1].count("waits for a review") == 3 and github.state().log == []


@pytest.mark.parametrize("more, why", [("must_run = [", "can't be read"), ('review = "huge"', "huge")])
def test_nothing_lands_by_settings_that_have_a_mistake_since_the_yes(github, more, why):
    """Who has to approve may be in the line that is lost."""
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    number = github.agree(7)
    github.settings(user=f'version = 1\n[repo."octocat/*"]\napproved_by = "label:owner-approved"\n{more}\n')
    fine, said = github.land(number)
    assert not fine and "your settings have a mistake about its repo, mend it first: " in said[-1] and why in said[-1]
    assert github.state().log == []


# All of it

def test_repos_go_side_by_side_and_one_holds_up_no_other(github):
    github.repo(fails=[["bad.py"]])
    github.repo(NOTES)
    github.pr(7, {"bad.py": "?\n"})
    github.pr(7, {"c.py": "c\n"}, NOTES)
    github.agree(7)
    code, said, err = github.start(github.agree(7, name=NOTES, lands=github.lands))
    assert code == 1 and not err
    assert [line for line in said if line.startswith("octocat/notes")] == [
        f"octocat/notes: landed notes#7: {link(7, NOTES)}", "octocat/notes: landed notes#7"]
    assert "octocat/hello: nothing landed. Not landed: hello#7 (red: test)" in said


def test_no_repo_waits_for_another(github, load, monkeypatch):
    lands = [{"url": link(7, name), "sha": "a7" * 20, "after": []} for name in (HELLO, NOTES)]
    number = load("yes").note({"lands": lands})
    both = threading.Barrier(2, timeout=10)
    monkeypatch.setattr(load("land").Repo, "run", lambda repo: both.wait() >= 0 and dict.fromkeys(repo.prs, ""))
    assert load("land").land(number)


def test_from_the_list_to_the_default_branch(github):
    three(github)
    run = github.world.run
    assert run("list").returncode == 0
    yes = run("yes", "hello#7", "hello#8", "--said", "merge 7 and 8")
    assert yes.returncode == 0, yes.stderr
    assert yes.stdout.splitlines()[1:] == [
        "Lands now, repos side by side:", "  octocat/hello: hello#7 and hello#8 joined, checked once",
        "software-factory land 1"]
    code, said, err = github.start(1)
    assert code == 0 and said[-1] == "octocat/hello: landed hello#7 and hello#8", err
    assert github.state().states == {7: "MERGED", 8: "MERGED", 9: "OPEN", 10: "MERGED"}


def test_a_step_from_the_list_until_it_is_done(github):
    github.repo()
    github.pr(7, {"c.py": "c\n"}, body=f"What and why.\n\n{SEED}")
    run = github.world.run
    assert "after its merge: `make seed`" in run("list").stdout
    assert run("yes", "1", "--then", "1", "--said", "merge 1 and do its then").returncode == 0
    assert "They agreed to it" in run("land", "1").stdout
    assert f"| 1 | [hello#7]({link(7)}) | Work 7 | +1 -0 | `make seed` |" in run("list").stdout
    assert run("done", "1").stdout == "ticked off in hello#7: `make seed`\n"
    assert github.state().prs["7"]["body"] == f"What and why.\n\n- [x] {SEED}"
    assert run("list").stdout.startswith("0 open PRs") and "seed" not in run("list").stdout


def test_nothing_happens_in_a_clone_of_the_users(github, monkeypatch):
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    clone, tree, temp = (github.world.tmp / name for name in ("clone", "tree", "temp"))

    def git(*args):
        return subprocess.run(["git", *args], cwd=clone, capture_output=True, text=True, check=True).stdout

    def look():
        return (git("status", "--porcelain", "--branch"), git("for-each-ref"), git("worktree", "list"),
                sorted((clone / ".git").iterdir()))
    clone.mkdir()
    git("clone", "-q", "https://github.com/octocat/hello", ".")
    git("worktree", "add", "-q", str(tree), "feat/7")
    before = look()
    monkeypatch.chdir(clone)
    temp.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(temp))
    assert github.land(github.agree(7))[0]
    assert look() == before and (tree / "c.py").exists() and not list(temp.iterdir())


def test_a_number_that_no_yes_has(github, load):
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    github.agree()   # a yes that lands nothing
    load("yes").note({"lands": [{"url": link(7), "sha": "a7" * 20}]})   # as version 0.1.0 noted it
    for wrong in (-1, 0, 1, 2, 3):
        code, said, err = github.start(wrong)
        assert code == 1 and not said
        assert err == (f"software-factory: there is no yes {wrong} that lands something: `software-factory yes` prints "
                       "the number\n")


def test_without_pr_flow_nothing_starts(github, monkeypatch):
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    number = github.agree(7)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    code, said, err = github.start(number)
    assert code == 1 and not said
    assert err.startswith("software-factory: pr-flow is not installed: landing needs pr-flow, or merge")


def test_a_read_that_fails_is_no_landing(github, load, monkeypatch):
    github.repo()
    github.pr(7, {"c.py": "c\n"})
    number = github.agree(7)
    github.world.gh.write_text("#!/bin/sh\necho 'HTTP 502' >&2\nexit 1\n")
    fine, said = github.land(number)
    assert not fine and said == ["octocat/hello: nothing landed. Not landed: hello#7 (GitHub could not be read, gh "
                                 'says "HTTP 502": try again in a minute)']
