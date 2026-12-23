"""mega-run: which moment a time names, which phase a run is in, and the weekly cap."""

import importlib.util
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest

_SRC = Path(__file__).parents[1] / "skills" / "mega-run" / "mega_run.py"
_spec = importlib.util.spec_from_file_location("mega_run", _SRC)
mr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mr)

USAGE = (
    "Plan\n\nCurrent week (all models): {}% used · day 1 of 7 · resets Dec 30 at 3am\nCurrent week (Fable): 99% used"
)


@pytest.fixture(autouse=True)
def new_york(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def at(text):
    return datetime.fromisoformat(text).timestamp()


def until(text, now):
    return datetime.fromtimestamp(mr.parse_until(text, at(now))[0]).isoformat(" ", "minutes")


# 2026-12-23 is a Wednesday.
@pytest.mark.parametrize(
    ("text", "now", "want"),
    [
        ("3am", "2026-12-23 14:00", "2026-12-24 03:00"),  # the 13-hour case
        ("3am", "2026-12-23 01:00", "2026-12-23 03:00"),
        ("3am", "2026-12-23 09:00", "2026-12-24 03:00"),
        ("5pm", "2026-12-23 14:00", "2026-12-23 17:00"),
        ("22:40", "2026-12-23 22:03", "2026-12-23 22:40"),
        ("03:00", "2026-12-23 22:03", "2026-12-24 03:00"),
        ("tonight 11:30 PM", "2026-12-23 14:00", "2026-12-23 23:30"),
        ("tonight 3am", "2026-12-23 22:00", "2026-12-24 03:00"),
        ("midnight", "2026-12-23 14:00", "2026-12-24 00:00"),
        ("12am", "2026-12-23 14:00", "2026-12-24 00:00"),
        ("12pm", "2026-12-23 09:00", "2026-12-23 12:00"),
        ("tomorrow at 9 a.m.", "2026-12-23 14:00", "2026-12-24 09:00"),
        ("fri noon", "2026-12-23 14:00", "2026-12-25 12:00"),
        ("wednesday 1pm", "2026-12-23 14:00", "2026-12-30 13:00"),
        ("Dec 24, 3am", "2026-12-23 14:00", "2026-12-24 03:00"),
        ("3am on January 2nd", "2026-12-23 14:00", "2027-01-02 03:00"),
        ("2026-12-24 3:30", "2026-12-23 14:00", "2026-12-24 03:30"),
        ("2026-12-24T03:30", "2026-12-23 14:00", "2026-12-24 03:30"),
        ("3am PT", "2026-12-23 14:00", "2026-12-24 06:00"),
        ("3am Europe/Berlin", "2026-12-23 14:00", "2026-12-23 21:00"),
    ],
)
def test_until(text, now, want):
    assert until(text, now) == want


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("3:30", "am or pm"),
        ("3", "no time of day"),
        ("1:59pm", "just passed"),
        ("today 3am", "in the past"),
        ("2026-12-22 3am", "in the past"),
        ("someday 3am", "cannot read the day"),
        ("Feb 30 3am", "not a date"),
        ("25:00", "not a time"),
        ("3am Mars/Base", "unknown time zone"),
    ],
)
def test_until_refuses(text, why):
    with pytest.raises(mr.Refused, match=why):
        mr.parse_until(text, at("2026-12-23 14:00"))


def test_a_night_with_a_clock_change_keeps_the_wall_time():
    assert until("3am", "2026-10-31 22:00") == "2026-11-01 03:00"
    assert mr.parse_until("3am", at("2026-10-31 22:00"))[0] - at("2026-10-31 22:00") == 6 * 3600


def test_a_utc_machine_must_be_told_the_zone(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    with pytest.raises(mr.Refused, match="add your zone"):
        mr.parse_until("3am", at("2026-12-23 14:00"))
    assert mr.parse_until("3am ET", at("2026-12-23 14:00")) == (at("2026-12-24 08:00"), "America/New_York")
    # a run that knows its zone needs no reminder when it is extended
    assert mr.parse_until("5am", at("2026-12-23 14:00"), "America/New_York")[0] == at("2026-12-24 10:00")


def test_length():
    got = [mr.parse_length(t) / 60 for t in ("2h", "90m", "2h30m", "1.5h", "2 hours", "45 min")]
    assert got == [120, 90, 150, 90, 120, 45]
    for bad in ("", "2", "soon", "0h"):
        with pytest.raises(mr.Refused):
            mr.parse_length(bad)


def run_of(hours, cap=None):
    return {"start": 0, "deadline": hours * 3600, "zone": None, "cap": cap, "ended": None}


def test_phases_by_clock():
    run, end = run_of(5), 5 * 60
    minutes = {0: "build", end - 51: "build", end - 50: "no-new-features", end - 30: "wind-down"}
    minutes |= {end - 15: "report", end - 5: "stop", end + 14: "stop", end + 15: "over"}
    assert {m: mr.phase(run, m * 60, None) for m in minutes} == minutes
    assert mr.phase({**run, "ended": 1}, 0, None) == "ended"


def test_a_short_run_still_has_time_to_build():
    assert mr.phase(run_of(0.5), 0, None) == "build"
    assert mr.phase(run_of(0.5), 29 * 60, None) == "stop"


def test_phases_by_cap():
    run = run_of(5, cap=80)

    def phase(percent, minute=0, read=0):
        return mr.phase(run, minute * 60, {"percent": percent, "at": read * 60})

    assert [phase(p) for p in (16, 78.9, 79, 80, 93)] == ["build", "build", "wind-down", "stop", "stop"]
    assert phase(80, minute=286, read=286) == "stop"  # the report phase does not hide the cap
    assert phase(79, minute=286, read=286) == "report"
    assert [phase(16, minute=m) for m in (29, 30)] == ["build", "hold"]
    assert phase(16, minute=275) == "wind-down"  # no reading does not stop the wind-down


# --- the command, against a real repo and a stand-in `claude` ---------------


class Bench:
    def __init__(self, tmp_path, monkeypatch):
        self.now, self.percent, self.calls, self.monkeypatch = at("2026-12-23 14:00"), 16, 0, monkeypatch
        self.repo = tmp_path / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        monkeypatch.chdir(self.repo)
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
        monkeypatch.setattr(mr.time, "time", lambda: self.now)
        monkeypatch.setattr(mr.time, "sleep", self.sleep)
        monkeypatch.setattr(mr.shutil, "which", lambda _: None)
        real = subprocess.run
        monkeypatch.setattr(
            mr.subprocess, "run", lambda cmd, **kw: self.claude() if cmd[0] == "claude" else real(cmd, **kw)
        )
        self.on_sleep = lambda: None

    def sleep(self, seconds):
        self.now += seconds
        self.on_sleep()

    def claude(self):
        self.calls += 1
        text = "Plan limits are unavailable" if self.percent is None else USAGE.format(self.percent)
        return subprocess.CompletedProcess([], 0, json.dumps({"result": text}), "")


@pytest.fixture
def bench(tmp_path, monkeypatch):
    return Bench(tmp_path, monkeypatch)


def test_start_prints_the_schedule_and_makes_the_run_directory(bench, capsys):
    assert mr.main(["start", "--until", "3am"]) == 0
    out = capsys.readouterr().out
    assert "deadline Thu Dec 24 03:00 EST (13h00m left)" in out
    assert "Thu Dec 24 02:55 EST  stop" in out
    run_dir = Path(out.split("run directory ")[1].splitlines()[0])
    assert (run_dir / "BRIEF.md").read_text().endswith("## This repo\n")
    assert {p.name for p in run_dir.iterdir()} >= {"ledger.md", "reports", "scratch"}
    assert bench.calls == 0  # no cap, no usage call


def test_one_run_at_a_time(bench, capsys):
    assert mr.main(["start", "--for", "2h"]) == 0
    assert mr.main(["start", "--for", "2h"]) == 2
    assert "a run is active" in capsys.readouterr().err
    assert mr.main(["end"]) == 0
    bench.now += 1
    assert mr.main(["start", "--for", "2h"]) == 0


def test_a_worktree_finds_the_run(bench, capsys, tmp_path):
    mr.main(["start", "--for", "2h"])
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    subprocess.run(["git", "worktree", "add", "-q", str(tmp_path / "wt")], check=True)
    bench.monkeypatch.chdir(tmp_path / "wt")
    assert mr.main(["status"]) == 0


@pytest.mark.parametrize(("percent", "why"), [(80, "no room"), (79, "no room"), (None, "cannot read weekly usage")])
def test_start_refuses_a_cap_it_cannot_honour(bench, capsys, percent, why):
    bench.percent = percent
    assert mr.main(["start", "--for", "2h", "--weekly-cap", "80"]) == 2
    assert why in capsys.readouterr().err
    assert mr.main(["status"]) == 2  # nothing was left behind


def test_wait_announces_every_phase_once(bench, capsys):
    mr.main(["start", "--for", "2h"])
    seen = []
    while not seen or seen[-1] != "over":
        capsys.readouterr()
        mr.main(["wait"])
        out = capsys.readouterr().out
        if out.startswith("PHASE CHANGE"):
            seen.append(out.split("phase ")[1].split(":")[0])
    assert seen == ["no-new-features", "wind-down", "report", "stop", "over"]


def test_wait_reports_a_phase_that_changed_while_nobody_waited(bench, capsys):
    mr.main(["start", "--for", "2h"])
    bench.now += 71 * 60
    began = bench.now
    mr.main(["wait"])
    assert "phase no-new-features" in capsys.readouterr().out
    assert bench.now == began


def test_wait_follows_an_extension(bench, capsys):
    mr.main(["start", "--for", "2h"])
    bench.now += 95 * 60
    mr.main(["wait"])
    assert "phase wind-down" in capsys.readouterr().out
    bench.on_sleep = lambda: (setattr(bench, "on_sleep", lambda: None), mr.main(["extend", "--for", "2h"]))
    mr.main(["wait"])
    out = capsys.readouterr().out
    assert "deadline Wed Dec 23 18:00 EST" in out
    assert "PHASE CHANGE" in out and "phase build" in out
    assert "phase build" in (mr.main(["status"]), capsys.readouterr().out)[1]


def test_wait_stops_at_the_cap_and_polls_sparingly(bench, capsys):
    mr.main(["start", "--until", "3am", "--weekly-cap", "18"])
    bench.on_sleep = lambda: setattr(bench, "percent", 18 if bench.now >= at("2026-12-23 14:12") else 16)
    mr.main(["wait"])
    out = capsys.readouterr().out
    assert "weekly usage 18%, cap 18%" in out and "phase stop" in out
    assert bench.calls == 4  # at the start, then every five minutes


def test_a_cap_can_be_added_later(bench, capsys):
    mr.main(["start", "--for", "2h"])
    assert mr.main(["extend", "--weekly-cap", "16"]) == 2
    assert mr.main(["extend", "--weekly-cap", "50"]) == 0
    out = capsys.readouterr().out
    assert "weekly usage 16%, cap 50%" in out and "deadline Wed Dec 23 16:00 EST" in out


def test_status_leaves_polling_to_wait(bench, capsys):
    mr.main(["start", "--until", "3am", "--weekly-cap", "80"])
    bench.now += 9 * 60
    mr.main(["status"])
    assert bench.calls == 1
    bench.now += 60
    mr.main(["status"])
    assert bench.calls == 2


def test_wait_returns_when_the_run_ends(bench, capsys):
    mr.main(["start", "--for", "2h"])
    mr.main(["end"])
    mr.main(["wait"])
    assert "phase ended" in capsys.readouterr().out
    assert mr.main(["extend", "--for", "1h"]) == 2


def test_usage_reads_the_all_models_line(bench, capsys):
    assert mr.main(["usage"]) == 0
    assert capsys.readouterr().out.startswith("Current week (all models): 16% used")
