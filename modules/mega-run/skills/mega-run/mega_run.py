#!/usr/bin/env python3
"""mega-run: the clock and the weekly-usage cap of an unattended fan-out run.

The skill orchestrates; this command holds what must not be guessed: when the run
stops, which phase it is in, and how much of the weekly limit is used. State lives
outside the checkout, one directory per run, shared by every worktree of the repo.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Minutes before the deadline at which each phase starts, for a run of two hours or
# more. A shorter run scales them down.
MARKS = (("stop", 5), ("report", 15), ("wind-down", 30), ("no-new-features", 50))
FULL_LENGTH = 120 * 60
OVER_AFTER = 15 * 60  # past the deadline: the session slept through the stop
CHECK_IN = 20 * 60  # `wait` returns at least this often, to look for stuck agents
USAGE_EVERY = 5 * 60
USAGE_LOST = 30 * 60  # no reading for this long: the cap is no longer enforced
TICK = 15

RULES = {
    "build": "Full speed. Refill every stream as agents finish.",
    "hold": "Weekly usage cannot be read, so the cap is not enforced. Start no new agents until it can.",
    "no-new-features": "Start no new features. Fixes, tests, reviews and merges go on.",
    "wind-down": "Last merges now. Start nothing new. Tell every agent to commit, push and hand back.",
    "report": "Merge nothing. Write the final report into the ledger.",
    "stop": "STOP every agent and background command now, whatever they are doing. "
    "Check that none is left, run `mega-run end`, then post the report.",
    "over": "The deadline has passed. Do no other work: stop what is left, run `mega-run end`, post the report.",
    "ended": "This run has ended. Do no more work for it.",
}

ZONES = {
    **dict.fromkeys(("et", "est", "edt"), "America/New_York"),
    **dict.fromkeys(("ct", "cst", "cdt"), "America/Chicago"),
    **dict.fromkeys(("mt", "mst", "mdt"), "America/Denver"),
    **dict.fromkeys(("pt", "pst", "pdt"), "America/Los_Angeles"),
    **dict.fromkeys(("utc", "gmt"), "UTC"),
}
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


class Refused(Exception):
    """Something the caller has to change; printed without a traceback."""


# --- when does the run stop -------------------------------------------------


def split_zone(text: str) -> tuple[str, str | None]:
    head, _, last = text.strip().rpartition(" ")
    if last.lower() in ZONES:
        return head, ZONES[last.lower()]
    if "/" in last and last[0].isalpha():
        try:
            return head, ZoneInfo(last).key
        except (ZoneInfoNotFoundError, ValueError):
            raise Refused(f"unknown time zone {last!r}") from None
    return text.strip(), None


def split_clock(text: str) -> tuple[str, int, int]:
    """(what is left, hour, minute). Refuses an hour that could be am or pm."""
    if m := re.search(r"\b(noon|midnight)\b", text):
        return text[: m.start()] + text[m.end() :], 12 if m[1] == "noon" else 0, 0
    if m := re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b\.?", text):
        hour, minute = int(m[1]), int(m[2] or 0)
        if not 1 <= hour <= 12 or minute > 59:
            raise Refused(f"{m[0]!r} is not a time")
        return text[: m.start()] + text[m.end() :], hour % 12 + (12 if m[3] == "p" else 0), minute
    if m := re.search(r"\b(\d{1,2}):(\d{2})\b", text):
        hour, minute = int(m[1]), int(m[2])
        if hour > 23 or minute > 59:
            raise Refused(f"{m[0]!r} is not a time")
        iso = re.search(r"\d{4}-\d\d-\d\d", text)
        if 1 <= hour <= 12 and not m[1].startswith("0") and not iso:
            raise Refused(f"{m[0]!r} could be am or pm: say which")
        return text[: m.start()] + text[m.end() :], hour, minute
    raise Refused(f"no time of day in {text!r}: use '3am', '11:30pm', '15:30', 'noon' or 'midnight'")


def parse_until(text: str, now: float, zone: str | None = None) -> tuple[float, str | None]:
    """The moment `text` names, as (epoch seconds, zone name or None for local time).

    A time alone means its next occurrence, so '3am' said at 2pm is tomorrow. `zone`
    applies when the text names none.
    """
    rest, named = split_zone(text)
    zone = named or zone
    if zone is None and time.timezone == 0 and not time.daylight:
        raise Refused("this machine's clock runs on UTC: add your zone, for example '3am ET'")
    tz = ZoneInfo(zone) if zone else None
    rest, hour, minute = split_clock(re.sub(r"(\d)t(\d)", r"\1 \2", rest.lower()))
    today = datetime.fromtimestamp(now, tz).replace(hour=hour, minute=minute, second=0, microsecond=0)
    words = [w for w in re.split(r"[\s,]+", rest) if w and w not in ("at", "on", "by", "until")]
    day = " ".join(words)

    if day in ("", "tonight"):
        when = today if today.timestamp() > now else today + timedelta(days=1)
        # Said just after that time: a slip far more often than a run of nearly a day.
        if when.timestamp() - now > 21 * 3600:
            raise Refused(f"{text!r} has just passed. Say 'tomorrow …' if you mean {when:%a %b %d %H:%M}")
    elif day == "today":
        when = today
    elif day == "tomorrow":
        when = today + timedelta(days=1)
    elif len(words) == 1 and day[:3] in DAYS and day.isalpha():
        when = today + timedelta(days=(DAYS.index(day[:3]) - today.weekday()) % 7)
        if when.timestamp() <= now:
            when += timedelta(days=7)
    elif m := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", day):
        when = on_date(today, int(m[1]), int(m[2]), int(m[3]))
    elif (m := re.fullmatch(r"([a-z]+)\.? (\d{1,2})(?:st|nd|rd|th)?(?: (\d{4}))?", day)) and m[1][:3] in MONTHS:
        month = MONTHS.index(m[1][:3]) + 1
        when = on_date(today, int(m[3] or today.year), month, int(m[2]))
        if not m[3] and when.timestamp() <= now:
            when = on_date(today, today.year + 1, month, int(m[2]))
    else:
        raise Refused(f"cannot read the day {day!r}: use today, tomorrow, a weekday, 'Dec 24' or 2026-12-24")
    if when.timestamp() <= now:
        raise Refused(f"{when:%a %b %d %H:%M} is in the past")
    return when.timestamp(), zone


def on_date(base: datetime, year: int, month: int, day: int) -> datetime:
    try:
        return base.replace(year=year, month=month, day=day)
    except ValueError:
        raise Refused(f"{year}-{month}-{day} is not a date") from None


def parse_length(text: str) -> float:
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)\s*h(?:ours?|rs?)?)?\s*(?:(\d+)\s*m(?:in(?:ute)?s?)?)?", text.strip().lower())
    seconds = float(m[1] or 0) * 3600 + int(m[2] or 0) * 60 if m else 0
    if not seconds:
        raise Refused(f"cannot read the length {text!r}: use '2h', '90m' or '2h30m'")
    return seconds


# --- weekly usage -----------------------------------------------------------


def read_weekly() -> tuple[float, str] | None:
    """(percent used, the whole line) from Claude Code's own /usage, or None.

    `claude -p "/usage"` runs locally: no model turn and no tokens. The flags keep it
    from loading plugins and hooks or leaving a session behind.
    """
    cmd = ["claude", "-p", "/usage", "--output-format", "json", "--no-session-persistence"]
    cmd += ["--setting-sources", "", "--strict-mcp-config"]
    try:
        out = subprocess.run(
            cmd, check=False, cwd=Path.home(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90
        )
        report = json.loads(out.stdout)["result"]
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None
    m = re.search(r"^Current week \(all models\): (\d+(?:\.\d+)?)% used.*$", str(report), re.MULTILINE)
    return (float(m[1]), m[0]) if m else None


def weekly(run_dir: Path, now: float, max_age: float) -> dict:
    """The last good reading {percent, at}, refreshed when the last try is older than max_age."""
    path = run_dir / "usage.json"
    last = json.loads(path.read_text())
    if now - last["tried"] >= max_age:
        got = read_weekly()
        last["tried"] = now
        if got:
            last.update(percent=got[0], at=now)
        save(path, last)
    return last


# --- the run ----------------------------------------------------------------


def save(path: Path, data: dict) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    tmp.replace(path)


def runs_root() -> Path:
    git = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], check=False, capture_output=True, text=True
    )
    if git.returncode:
        raise Refused("not in a git repository")
    common = Path(git.stdout.strip())
    checkout = common.parent if common.name == ".git" else common
    state = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    return Path(state).expanduser() / "mega-run" / str(checkout).strip("/").replace("/", "-")


def latest(root: Path) -> Path | None:
    found = sorted(root.glob("*/run.json"))
    return found[-1].parent if found else None


def current() -> tuple[Path, dict]:
    run_dir = latest(runs_root())
    if run_dir is None:
        raise Refused("no run in this repo: `mega-run start` first")
    return run_dir, json.loads((run_dir / "run.json").read_text())


def marks(run: dict) -> list[tuple[str, float]]:
    """(phase, epoch it starts), latest first."""
    scale = min(1.0, (run["deadline"] - run["start"]) / FULL_LENGTH)
    return [(name, run["deadline"] - minutes * 60 * scale) for name, minutes in MARKS]


def phase(run: dict, now: float, usage: dict | None) -> str:
    if run["ended"]:
        return "ended"
    if now >= run["deadline"] + OVER_AFTER:
        return "over"
    by_clock = next((name for name, at in marks(run) if now >= at), "build")
    if usage is None:
        return by_clock
    percent = usage["percent"] or 0
    if percent >= run["cap"]:
        return "stop"
    if by_clock not in ("build", "no-new-features"):
        return by_clock
    if percent >= run["cap"] - 1:  # the last point pays for pushing and handing back
        return "wind-down"
    return "hold" if now - usage["at"] >= USAGE_LOST else by_clock


def look(run_dir: Path, run: dict, now: float, max_age: float = USAGE_EVERY) -> tuple[str, dict | None]:
    usage = weekly(run_dir, now, max_age) if run["cap"] is not None and not run["ended"] else None
    return phase(run, now, usage), usage


def clock(at: float, zone: str | None) -> str:
    local = datetime.fromtimestamp(at, ZoneInfo(zone)) if zone else datetime.fromtimestamp(at).astimezone()
    return f"{local:%a %b %d %H:%M %Z}"


def span(seconds: float) -> str:
    minutes = round(abs(seconds) / 60)
    return f"{minutes // 60}h{minutes % 60:02d}m"


def describe(run: dict, now: float, name: str, usage: dict | None) -> str:
    left = run["deadline"] - now
    line = f"{clock(now, run['zone'])} · deadline {clock(run['deadline'], run['zone'])}"
    line += f" ({span(left)} {'left' if left >= 0 else 'ago'})"
    if usage is not None:
        seen = "unreadable" if usage["percent"] is None else f"{usage['percent']:g}%"
        line += f" · weekly usage {seen}, cap {run['cap']:g}%"
        if now - usage["at"] >= 2 * USAGE_EVERY:
            line += f" (last read {span(now - usage['at'])} ago)"
    return f"{line}\nphase {name}: {RULES[name]}"


def schedule(run: dict) -> str:
    return "\n".join(f"  {clock(at, run['zone'])}  {name}" for name, at in reversed(marks(run)))


# --- commands ---------------------------------------------------------------


def new_deadline(args: argparse.Namespace, base: float, now: float, zone: str | None) -> tuple[float, str | None]:
    if args.length:
        return base + parse_length(args.length), zone
    return parse_until(args.until, now, zone)


def first_reading(cap: float, now: float) -> dict:
    """The usage reading a new cap starts from. Refuses a cap that cannot be enforced."""
    if not 1 <= cap <= 100:
        raise Refused("the weekly cap is a percent from 1 to 100")
    got = read_weekly()
    if got is None:
        raise Refused('cannot read weekly usage (`claude -p "/usage"` gave no percent), so no cap can be enforced')
    if got[0] >= cap - 1:
        raise Refused(f"weekly usage is already {got[0]:g}%: a {cap:g}% cap leaves no room to work")
    return {"percent": got[0], "at": now, "tried": now}


def cmd_start(args: argparse.Namespace) -> None:
    now = time.time()
    root = runs_root()
    if old := latest(root):
        run = json.loads((old / "run.json").read_text())
        if phase(run, now, None) not in ("ended", "over"):
            raise Refused(f"a run is active until {clock(run['deadline'], run['zone'])}: extend it, or `mega-run end`")
    deadline, zone = new_deadline(args, now, now, None)
    usage = None if args.weekly_cap is None else first_reading(args.weekly_cap, now)
    run_dir = root / f"{datetime.fromtimestamp(now):%Y%m%d-%H%M%S}"
    for name in ("reports", "scratch"):
        (run_dir / name).mkdir(parents=True)
    if usage:
        save(run_dir / "usage.json", usage)
    shutil.copy(Path(__file__).with_name("references") / "brief.md", run_dir / "BRIEF.md")
    run = {"start": now, "deadline": deadline, "zone": zone, "cap": args.weekly_cap, "ended": None}
    (run_dir / "ledger.md").write_text(f"# Ledger\nSTART {clock(now, zone)}\n")
    (run_dir / "told").write_text("build")
    save(run_dir / "run.json", run)
    print(describe(run, now, *look(run_dir, run, now)))
    print(f"run directory {run_dir}\n{schedule(run)}")


def cmd_extend(args: argparse.Namespace) -> None:
    now = time.time()
    run_dir, run = current()
    if run["ended"]:
        raise Refused("the run has ended: `mega-run start` a new one")
    if args.length or args.until:
        run["deadline"], run["zone"] = new_deadline(args, max(run["deadline"], now), now, run["zone"])
    if args.weekly_cap is not None:
        save(run_dir / "usage.json", first_reading(args.weekly_cap, now))
        run["cap"] = args.weekly_cap
    save(run_dir / "run.json", run)
    print(describe(run, now, *look(run_dir, run, now)))
    print(schedule(run))


def cmd_status(_: argparse.Namespace) -> None:
    now = time.time()
    run_dir, run = current()
    # Every agent runs this. `wait` keeps the reading fresh, so only a dead `wait` makes them read usage.
    print(describe(run, now, *look(run_dir, run, now, max_age=2 * USAGE_EVERY)))
    print(f"run directory {run_dir}")


def cmd_wait(_: argparse.Namespace) -> None:
    """Return when the phase is not the one last announced, or after CHECK_IN."""
    if shutil.which("caffeinate"):  # a sleeping Mac would miss the deadline
        subprocess.Popen(["caffeinate", "-is", "-w", str(os.getpid())], stdout=subprocess.DEVNULL)
    began = time.time()
    run_dir, _run = current()
    told = run_dir / "told"  # its own file, so that a concurrent `extend` is never overwritten
    while True:
        now = time.time()
        run = json.loads((run_dir / "run.json").read_text())  # again each time: `extend` and `end` change it
        name, usage = look(run_dir, run, now)
        news = name != told.read_text()
        if news or name == "ended" or now - began >= CHECK_IN:
            print("PHASE CHANGE" if news else "CHECK-IN: look for stuck agents, refill the streams, wait again")
            print(describe(run, now, name, usage))
            told.write_text(name)
            return
        time.sleep(TICK)


def cmd_end(_: argparse.Namespace) -> None:
    run_dir, run = current()
    save(run_dir / "run.json", {**run, "ended": time.time()})
    print(f"ended {clock(time.time(), run['zone'])} · {run_dir}")


def cmd_usage(_: argparse.Namespace) -> None:
    got = read_weekly()
    if got is None:
        raise Refused('`claude -p "/usage"` gave no weekly percent')
    print(got[1])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mega-run", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(required=True, metavar="command")
    for name, run, text in (
        ("start", cmd_start, "open a run in this repo and print its schedule"),
        ("status", cmd_status, "time, deadline, weekly usage and what the phase allows"),
        ("wait", cmd_wait, "block until the phase changes, or 20 minutes; run it in the background"),
        ("extend", cmd_extend, "move the deadline (--for adds to it) or change the cap"),
        ("end", cmd_end, "mark the run as over"),
        ("usage", cmd_usage, "print the weekly usage percent"),
    ):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(run=run)
        if name in ("start", "extend"):
            when = sub.add_mutually_exclusive_group(required=name == "start")
            when.add_argument("--until", metavar="WHEN", help="'3am', 'tomorrow 9:30pm', 'fri noon', 'Dec 24 3am ET'")
            when.add_argument("--for", dest="length", metavar="LENGTH", help="'2h', '90m', '2h30m'")
            sub.add_argument("--weekly-cap", type=float, metavar="PERCENT", help="stop at this weekly usage")
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except Refused as why:
        print(f"mega-run: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
