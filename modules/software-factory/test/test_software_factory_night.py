"""One night, from the evening in which the user starts a set of items to the morning that says what became of it.

The programs are the real ones, pr-flow too, and the main session runs each as a program of its own, so nothing is known
but what stands in files and on GitHub. Played here are:
- GitHub (software_factory_hub.py): its branches are real git, and every pull request was opened and pushed an hour ago
- the tracker, which is a file. It closes an item once its pull request is merged
- the builders: each takes 40 minutes and hands back a finished draft
- the main session: `wake` does what the skill tells it to do on every wake, whatever the watcher said
All read one clock, which jumps ahead when the watcher sleeps."""
import io
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import UTC, datetime

import pytest
from test_software_factory_asked import table
from test_software_factory_land import HELLO, HUB, MODULE, NOTES, github  # noqa: F401
from test_software_factory_sidebar import TABLES

EVENING = datetime(2026, 12, 17, 21, 0, tzinfo=UTC).timestamp()   # a Thursday
MINUTE, HOUR = 60, 3600

# What each item waits for, and how its pull request differs from a good one.
ITEMS = {
    "EX-1": {},
    "EX-2": {"needs": ["EX-1"]},
    "EX-3": {"needs": ["EX-2"]},
    "EX-4": {"files": {"broken.py": "?\n"}},                  # its test fails
    "EX-5": {"needs": ["EX-4"]},
    "EX-6": {"asks": "\n\nAsks: in French too?"},
    "EX-7": {"repo": NOTES},                                  # a merge there deploys
    "EX-8": {"by": {"name": "hubot", "trusted": False}},      # a stranger wrote it
    "EX-9": {},
    "EX-10": {"files": {".github/workflows/nightly.yml": "on: schedule\n"}},   # it changes what GitHub runs by itself
}
SETTINGS = """version = 1
clones = ["{}/*"]
[on]
parts = ["tracker"]
[repo."octocat/notes"]
deploys = "the public blog"
[[alone]]
do = "land"
repos = ["octocat/hello"]
only = [".wiki/"]
said = "you may merge wiki pull requests once green"
"""
TRACKER = """contract = 1
about = "A file"
[read]
run = ["python3", "read.py"]
gives = ["items"]
key = 'EX-\\d+'
"""
READ = 'import json; print(json.dumps({"items": json.load(open("items.json")), "whole": True}))'
CLOCK = 'import os, time; time.time = lambda: float(open(os.environ["NIGHT"]).read())'   # every Python loads this
GH = """#!/bin/sh
case "$*" in
*"query={{repository(owner:"*)   # whether the repo itself says that a merge deploys
    echo '{{"data": {{"repository": {{"defaultBranchRef": {{"name": "main"}}, "marker": null}}}}}}' ;;
*) exec "{python}" "{hub}" "$@" ;;
esac
"""
CLAUDE = """#!{python}
import json, sys, time
from pathlib import Path
file, args = Path(__file__).with_name("builders.json"), sys.argv[1:]
rows = json.loads(file.read_text())
if args[0] == "--bg":
    name = args[args.index("--name") + 1]
    rows.append({{"id": name, "sessionId": name, "name": name, "kind": "background", "state": "working",
                 "status": "busy", "began": time.time()}})
    file.write_text(json.dumps(rows))
    print("backgrounded ·", name.split()[1])
else:
    print(file.read_text())
"""


class Crash(Exception):
    """The main session is gone, and the `land` that it ran."""


class Night:
    def __init__(self, github, load, world, monkeypatch, capsys):   # noqa: F811
        self.github, self.world, self.capsys, self.env = github, world, capsys, monkeypatch
        self.watch, self.store, self.reads = load("watch"), load("store"), load("reads")
        self.bin, self.tracker = world.tmp / "bin", world.config / "parts" / "tracker"
        self.items, self.started, self.heard = {}, [], []
        self.most, self.crashes_at, self.last_read = 0, "", 0

        self.clock = world.tmp / "clock" / "now"
        self.clock.parent.mkdir()
        self.clock.write_text(str(EVENING))
        (self.clock.parent / "sitecustomize.py").write_text(CLOCK)
        for name, value in {"PYTHONPATH": self.clock.parent, "NIGHT": self.clock, "TZ": "UTC",
                            "SWITCHBOARD_HOME": world.tmp, "PATH": f"{self.bin}:{os.environ['PATH']}"}.items():
            monkeypatch.setenv(name, str(value))
        time.tzset()
        monkeypatch.setattr(time, "time", lambda: float(self.clock.read_text()))
        self.really_sleep = time.sleep
        monkeypatch.setattr(time, "sleep", self.sleep)
        monkeypatch.setattr(self.store, "save", self.save)
        monkeypatch.setattr(self.watch, "POLL", 15 * MINUTE)   # or the test takes a minute more

        world.gh.write_text(GH.format(python=sys.executable, hub=HUB))
        for repo in (HELLO, NOTES):
            github.repo(repo, fails=[["broken.py"]])
            config = world.tmp / "code" / repo[8:] / ".git" / "config"
            config.parent.mkdir(parents=True)
            config.write_text(f'[remote "origin"]\n\turl = https://github.com/{repo}.git\n')
        trusted = {str(world.tmp / "code" / repo[8:]): {"hasTrustDialogAccepted": True} for repo in (HELLO, NOTES)}
        (world.claude / ".claude.json").write_text(json.dumps({"projects": trusted}))
        world.settings(user=SETTINGS.format(world.tmp / "code"))
        self.tracker.mkdir(parents=True)
        (self.tracker / "part.toml").write_text(TRACKER)
        (self.tracker / "read.py").write_text(READ)
        for name, does in {"claude": CLAUDE.format(python=sys.executable), "switchboard": "#!/bin/sh\n"}.items():
            (self.bin / name).write_text(does)
            (self.bin / name).chmod(0o755)
        (self.bin / "builders.json").write_text("[]")
        with closing(sqlite3.connect(world.tmp / "switchboard.db")) as db:
            db.executescript(TABLES)
            db.execute("INSERT INTO sessions VALUES ('b', 'builder', ?, 0, NULL, '', '', ?)",
                       (os.getpid(), str(world.tmp / "code/hello")))
            db.commit()

    def save(self, path, data):
        """store.save, by this clock."""
        path.write_text(json.dumps(data))
        os.utime(path, (time.time(),) * 2)

    # What goes on around the main session

    def sleep(self, seconds):
        """The watcher waits. Meanwhile builders finish, and the plugin's timer has the tracker read."""
        if seconds < 1:   # Python waits so for a program to end, in several threads at once
            return self.really_sleep(seconds)
        self.clock.write_text(str(time.time() + seconds))
        builders = json.loads((self.bin / "builders.json").read_text())
        for one in builders:
            if one["status"] == "busy" and time.time() - one["began"] >= 40 * MINUTE:
                self.hand_back(one["name"].split()[1])
                one |= {"state": "done", "status": "idle"}
        (self.bin / "builders.json").write_text(json.dumps(builders))
        if time.time() - self.last_read >= 5 * MINUTE:
            self.timer()

    def timer(self):
        """What the plugin's timer does: has the tracker read. Returns what it submits to the session, or None."""
        self.last_read = time.time()
        for pr in self.github.state().prs.values():
            if pr["state"] == "MERGED" and pr["body"]:
                self.items[pr["body"].split()[1]]["state"] = "done"
        for item in self.items.values():
            item["needs"] = [{"key": need["key"], "state": self.items[need["key"]]["state"]} for need in item["needs"]]
        (self.tracker / "items.json").write_text(json.dumps([*self.items.values()]))
        self.env.setattr(sys, "stdin", io.StringIO(json.dumps({"so_far": None, "made": [], "limits": []})))
        self.capsys.readouterr()
        self.reads.main([self.session])
        return json.loads(self.capsys.readouterr().out).get("wake")

    def add(self, key, needs=(), repo=HELLO, by=None, **_):
        """The user's tracker lists one more item, groomed and picked."""
        self.items[key] = {"key": key, "title": f"Work of {key}", "url": f"https://tracker.example/{key}",
                           "state": "open", "word": "Todo", "by": by or {"name": "Mona", "trusted": True}, "mine": True,
                           "repo": repo, "marks": ["groomed", "picked"], "needs": [{"key": need} for need in needs]}

    def hand_back(self, key):
        """A builder has finished: its draft is there, and `packet` has kept its commit."""
        work, number = ITEMS[key], int(key[3:])
        repo = work.get("repo", HELLO)
        url = self.github.pr(number, work.get("files", {f"{key}.py": "new\n"}), name=repo, draft=True,
                             title=f"Work of {key}", body=f"Fixes {key}{work.get('asks', '')}")
        head = self.github.state(repo).prs[str(number)]["sha"]
        self.store.save(self.store.PACKETS(), {**self.store.load(self.store.PACKETS()), url: head})
        self.claims("DELETE FROM leases WHERE resource = ?", f"ticket:{key}")

    def claims(self, change, *values):
        with closing(sqlite3.connect(self.world.tmp / "switchboard.db")) as db:
            db.execute(change, values)
            db.commit()

    # The main session

    def session_begins(self, name):
        """It knows nothing of the one before. Its first watcher makes it the one that reads."""
        self.session = name
        self.env.setenv("CLAUDE_CODE_SESSION_ID", name)
        self.store.LOCK().write_text(f"0\n{name}")
        self.timer()

    def run(self, *args):
        """What a command of the factory prints. One `land` starts some 40 programs, which takes a minute on a busy
        computer. So a command hangs when it asks GitHub nothing for so long, or asks it without end."""
        before = asked = len(self.github.asked())
        p = subprocess.Popen([sys.executable, str(MODULE / "bin/software-factory"), *args], text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                             stdin=subprocess.DEVNULL)
        while True:
            try:
                said, wrong = p.communicate(timeout=50)
                break
            except subprocess.TimeoutExpired:
                last, asked = asked, len(self.github.asked())
                if not last < asked < before + 500:
                    os.killpg(p.pid, signal.SIGKILL)
                    raise
        if p.returncode < 0:
            raise Crash
        assert not wrong, wrong
        return said.splitlines()

    def says(self, *items):
        """The user asks for a set of these items, is shown it, and lets it land. It is their last prompt of the day."""
        shown = self.run("set", "notes", *items)
        self.run("set", "notes", "--said", "build these tonight")
        self.run("set", "notes", "--land", "yes, good night")
        self.store.LAST_PROMPT().touch()
        os.utime(self.store.LAST_PROMPT(), (time.time(),) * 2)
        return shown

    def wake(self):
        """Reads what its builders said, starts what may start now, and lands what may land without asking."""
        for one in json.loads((self.bin / "builders.json").read_text()):
            if one["status"] == "idle" and one["name"] not in self.heard:
                self.run("report", one["name"].split()[1])
                self.heard.append(one["name"])
        for row in json.loads("\n".join(self.run("sidebar")))["start"]["build"]:
            key, repo, brief = row["key"], self.items[row["key"]]["repo"], self.world.tmp / "brief"
            brief.write_text(f"Work: {row['title']}\nRepo: {repo}, clone: {self.world.tmp}/code/{repo[8:]}\n")
            self.run("start", key, row["title"], str(brief))
            self.claims("INSERT INTO leases VALUES (?, 'b', 'builder', 'factory: 3 build · it', ?, ?)",
                        f"ticket:{key}", time.time(), time.time() + HOUR)
            self.started.append(key)
        builders = json.loads((self.bin / "builders.json").read_text())
        self.most = max(self.most, sum(one["status"] == "busy" for one in builders))
        may_land = "\n".join(self.run("alone"))
        for name, number in re.findall(r"^(\S+#\d+) .*?software-factory land (\d+)$", may_land, re.S | re.M):
            if name == self.crashes_at:
                self.github.change(kill=1)   # it dies with the first thing that it changes on GitHub
                self.crashes_at = ""
            self.run("land", number)

    def told_to_go_on(self):
        """When the timer submits its prompt to the session. No watcher runs."""
        for _ in range(100):
            if self.timer():
                return time.time()
            self.sleep(5 * MINUTE)
        raise AssertionError("nobody told it to go on")

    def watcher(self):
        """The lines with which one watcher ends."""
        self.capsys.readouterr()
        self.watch.main([])
        return self.capsys.readouterr().out.splitlines()

    def until_morning(self):
        """Does its work on every wake, until the watcher gives what the user hears in the morning."""
        self.wake()
        while (lines := self.watcher())[0] != "morning":
            self.wake()
        return lines

    def landed(self, repo=HELLO):
        """The numbers of what was merged, in order."""
        return [int(line.split()[1]) for line in self.github.state(repo).log if line.startswith("merge ")]


@pytest.fixture
def night(github, load, world, monkeypatch, capsys):   # noqa: F811
    yield Night(github, load, world, monkeypatch, capsys)
    monkeypatch.undo()
    time.tzset()


def test_ten_items_a_crash_and_a_new_session(night):
    for key, work in ITEMS.items():
        night.add(key, **work)
    night.github.pr(40, {".wiki/hello.md": "Hello\n"})      # two of the user's own, green and out of draft: for the
    night.github.pr(50, {"other.py": "?\n"})                # first there is a rule in the settings, for the other none
    night.session_begins("the evening")
    shown = night.says(*ITEMS)
    assert "The longest chain, one after the other: EX-1, EX-2, EX-3" in shown
    assert "- EX-8 (Work of EX-8): someone outside your team wrote it" in shown
    assert "- octocat/notes: the public blog" in shown
    night.add("EX-11")                                       # nobody asked for this one

    night.crashes_at = "hello#9"
    with pytest.raises(Crash):
        night.until_morning()
    night.session_begins("another one")
    morning = night.until_morning()

    assert night.landed() == [40, 1, 9, 2, 3]
    assert night.landed(NOTES) == []
    assert night.started == ["EX-1", "EX-4", "EX-6", "EX-7", "EX-9", "EX-10", "EX-2", "EX-3"] and night.most == 5
    assert morning[:2] == ["morning", "set notes: 4 of 10 done · 1 at work · 1 waits · on you: EX-6, EX-7, EX-8, EX-10"]
    assert {key[1:].partition("]")[0]: how for key, _, how in table(night.run("set"))} == {
        "EX-1": "done", "EX-2": "done", "EX-3": "done", "EX-9": "done",
        "EX-4": "at work: red: test",
        "EX-5": "waits: blocked by EX-4 (todo)",
        "EX-6": 'you: read it and approve; asks you: "in French too?"',
        "EX-7": "you: read it and approve",
        "EX-8": "you: say go: someone outside your team wrote it",
        "EX-10": "you: read it and approve"}


@pytest.mark.parametrize("hours, limit", [(3, {"quotaLimits": {"resetsAt": EVENING + 3 * HOUR}}), (0, {})],
                         ids=["a usage limit", "a lost connection"])
def test_a_turn_that_breaks_off_in_the_night(night, world, hours, limit):
    """The main session does nothing any more, whatever the watcher told it. Only the plugin's timer goes on."""
    night.add("EX-1")
    night.add("EX-2", needs=["EX-1"])
    night.session_begins("the evening")
    night.says("EX-1", "EX-2")
    night.wake()
    night.watcher()
    broke_off = time.time()
    said = {"type": "assistant", "uuid": "u", "timestamp": datetime.fromtimestamp(broke_off, UTC).isoformat(),
            "message": {"content": []}, "isApiErrorMessage": True, **limit}
    log = world.claude / "projects" / "-code" / "the evening.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps(said))
    over = EVENING + hours * HOUR if hours else broke_off
    assert 5 * MINUTE < night.told_to_go_on() - over <= 10 * MINUTE, "soon after it is over, and not before"

    log.unlink()   # its next turn ends well
    assert night.until_morning()[1] == 'the set "notes" is over: all 2 items are done'
    assert night.landed() == [1, 2]
