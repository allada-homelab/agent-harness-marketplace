import fcntl
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

CLI = Path(__file__).resolve().parents[1] / "skills" / "plugin-tuneup" / "tuneup.py"
NOW = datetime.now(timezone.utc)


def ago(**time):
    return (NOW - timedelta(**time)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Machine:
    """A home folder with one installed plugin, `demo`, a helper plugin beside it, and transcripts."""

    def __init__(self, home):
        self.config, self.state = home / ".claude", home / "state"
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "USER": "jordanx", "CLAUDE_CONFIG_DIR": str(self.config),
                    "PLUGIN_TUNEUP_HOME": str(self.state), "GIT_CONFIG_GLOBAL": os.devnull}
        self.cache = self.config / "plugins" / "cache" / "market"
        self.demo = self.cache / "demo" / "1.1.0"
        self.write(self.demo / ".claude-plugin/plugin.json", json.dumps({"name": "demo", "version": "1.1.0"}))
        self.write(self.demo / "skills/demo/SKILL.md", "---\nname: demo\ndescription: does it\n---\n\nRun `demo go`.\n")
        self.write(self.demo / "skills/other/SKILL.md", "---\nname: other\ndescription: more\n---\n\nHi.\n")
        self.write(self.demo / "bin/demo", "#!/bin/sh\necho hi\n")
        self.write(self.demo / "hooks/hooks.json", json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/guard.py"'}]}]}}))
        self.write(self.demo / "hooks/guard.py", 'print("this command would remove the whole build, so say which part")\n')
        self.write(self.cache / "helper/2.0.0/bin/helper-cli", "#!/bin/sh\n")
        old = self.cache / "demo" / "1.0.0"
        old.mkdir()
        os.utime(old, ((NOW - timedelta(days=9)).timestamp(),) * 2)
        os.utime(self.demo, ((NOW - timedelta(days=4)).timestamp(),) * 2)
        self.install({"demo@market": self.demo, "helper@market": self.cache / "helper/2.0.0"})
        (self.config / "projects/p").mkdir(parents=True)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def install(self, plugins):
        self.write(self.config / "plugins/installed_plugins.json", json.dumps(
            {"plugins": {k: [{"installPath": str(v), "lastUpdated": "2026"}] for k, v in plugins.items()}}))

    def session(self, name, *rows):
        self.write(self.config / "projects/p" / f"{name}.jsonl", "".join(json.dumps(r) + "\n" for r in rows))

    def __call__(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(CLI), *map(str, args)], check=False, env=self.env, text=True, capture_output=True)
        assert (p.returncode == 0) == ok, p.stdout + p.stderr
        return p.stdout + p.stderr


@pytest.fixture
def machine(tmp_path):
    return Machine(tmp_path / "home")


def typed(text, when, ident):
    return {"type": "user", "uuid": ident, "timestamp": when, "message": {"role": "user", "content": text}}


def call(ident, when, name="Bash", **given):
    return {"type": "assistant", "uuid": f"u{ident}", "timestamp": when,
            "message": {"content": [{"type": "tool_use", "id": ident, "name": name, "input": given}]}}


def result(ident, when, text, bad=True):
    return {"type": "user", "uuid": f"r{ident}", "timestamp": when,
            "message": {"content": [{"type": "tool_result", "tool_use_id": ident, "is_error": bad, "content": text}]}}


# ---- show

def test_show_lists_the_parts_and_a_version_that_differs(machine):
    machine.write(machine.demo / "package.json", json.dumps({"version": "1.0.9"}))
    out = machine("show", "demo")
    for part in ("demo 1.1.0", "skill demo: 1 lines, description 7 characters", "hook PreToolUse Bash", "command demo", "VERSIONS DIFFER"):
        assert part in out, out


def test_show_names_what_ties_it_to_one_setup(machine):
    machine.write(machine.demo / "skills/demo/x.py", 'P = "/Users/somebody/notes"\nos.environ["DEMO_TOKEN"]\n# for Jordanx\n')
    machine.write(machine.demo / "skills/demo/SKILL.md", "---\nname: demo\n---\n\nRun `helper-cli go` then `gh pr view`, or helper:thing.\n")
    machine.write(machine.demo / "test/test_x.py", 'P = "/Users/somewhereelse/notes"\n')
    out = machine("show", "demo")
    for lead in ("private path or address: /Users/somebody  x1  skills/demo/x.py:1", "environment variable: DEMO_TOKEN",
                 "this person: Jordanx", "another plugin's command: helper-cli", "a program: gh", "another plugin: helper:thing"):
        assert lead in out, out
    assert "somewhereelse" not in out


def test_a_plugin_in_two_marketplaces_means_the_one_that_is_on(machine):
    machine.install({"demo@market": machine.demo, "demo@old": machine.demo})
    assert "name one" in machine("show", "demo", ok=False)
    machine.write(machine.config / "settings.json", json.dumps({"enabledPlugins": {"demo@market": True, "demo@old": False}}))
    assert "demo 1.1.0" in machine("show", "demo")


# ---- evidence

def test_evidence_counts_uses_and_failures_per_version(machine):
    machine.session("s1", typed("run demo for me", ago(days=2), "a"), call("1", ago(days=2), command="cd x && demo go --n 5"),
                    result("1", ago(days=2), "Exit code 2\nsome output\ndemo: no such thing 5 on origin/main in /tmp/x"))
    machine.session("s2", call("2", ago(days=6), command="demo go"), result("2", ago(days=6), "fine", bad=False))
    out = machine("evidence", "demo")
    assert "2 uses in 2 sessions" in out
    assert "1.0.0?: 1, 0, 0, 1" in out and "1.1.0?: 1, 1, 0, 1" in out, out
    assert "1x in 1 session(s) demo go: Exit code 2: demo: no such thing N on origin/main in <path>\n      ./p/s1.jsonl" in out
    assert "run demo for me" in out


def test_evidence_takes_the_version_a_session_names(machine):
    machine.session("s", call("1", ago(days=1), command=f"python3 {machine.cache}/demo/1.0.0/bin/demo go"))
    assert "  1.0.0: 1, 0, 0, 1" in machine("evidence", "demo")


def test_evidence_counts_a_repeated_row_once_and_a_mention_never(machine):
    rows = [call("1", ago(days=1), command="demo go"), call("2", ago(days=1), command="echo demo; grep demo notes; cat demo.md")]
    machine.session("s1", *rows)
    machine.session("s2", *rows)
    assert "1 uses in 1 sessions" in machine("evidence", "demo")


def test_evidence_for_one_skill_leaves_the_rest_of_the_plugin_out(machine):
    machine.session("s", call("1", ago(days=1), name="Skill", skill="demo:other"), call("2", ago(days=1), name="Skill", skill="demo:demo"))
    out = machine("evidence", "demo/other")
    assert "1 uses in 1 sessions" in out and "demo:other 1" in out


def test_evidence_shows_what_the_plugins_hooks_did_and_not_what_others_did(machine):
    said = "PreToolUse:Bash hook error: [command hook 3]: this command would remove the whole build, so say which part"
    machine.session("s", call("1", ago(days=1), command="rm -r out"), result("1", ago(days=1), said),
                    call("2", ago(days=1), command="ls"), result("2", ago(days=1), "PreToolUse:Bash hook error: [command hook 4]: not today, friend"))
    out = machine("evidence", "demo")
    assert "1x in 1 session(s) PreToolUse:Bash blocked: this command would remove" in out, out
    assert "1.1.0?: 0, 0, 1, 1" in out, out
    assert "not today" not in out


def test_evidence_leaves_out_its_own_runs_and_excluded_sessions(machine):
    machine.session("tuning", call("1", ago(days=1), command="plugin-tuneup begin demo"), call("2", ago(days=1), command="demo go"))
    machine.session("s3", call("3", ago(days=1), command="demo go"))
    assert "1 uses in 1 sessions" in machine("evidence", "demo")
    out = machine("evidence", "demo", "--exclude", "s3")
    assert "0 uses in 0 sessions" in out and "s3, tuning" in out


def test_around_shows_the_conversation_at_a_moment(machine):
    when = ago(days=2)
    machine.session("s", *[typed(f"early {n}", ago(days=3), f"e{n}") for n in range(9)], call("1", when, command="demo go"),
                    result("1", ago(days=1), "Exit code 2\nno"), typed("do it by hand then", ago(hours=1), "z"))
    out = machine("around", "./p/s.jsonl", when, "--rows", 3)
    assert "early 5" not in out and "early 6" in out
    assert 'Bash {"command": "demo go"}' in out and "ERROR: Exit code 2 no" in out and "user: do it by hand then" in out


def test_a_folder_that_is_one_skill_is_a_target(machine):
    machine.write(machine.config / "skills/solo/SKILL.md", "---\nname: solo\ndescription: alone\n---\n\nHi.\n")
    assert "skill solo: 1 lines" in machine("show", machine.config / "skills/solo")
    machine.session("s", call("1", ago(days=1), name="Skill", skill="solo"))
    assert "1 uses in 1 sessions" in machine("evidence", machine.config / "skills/solo")


def test_evidence_starts_where_the_run_says(machine):
    machine.session("s", call("1", ago(days=5), command="demo go"), call("2", ago(days=1), command="demo go"))
    machine("begin", "demo", "--since", ago(days=2).replace("Z", "+00:00"))
    assert "1 uses" in machine("evidence", "demo")
    assert "2 uses" in machine("evidence", "demo", "--since", ago(days=9).replace("Z", "+00:00"))


# ---- the ledger

def test_the_second_run_starts_from_the_first(machine):
    assert "run 1 of demo at version 1.1.0, full" in machine("begin", "demo")
    machine("add", "demo", "bug", "go fails without a network")
    machine("add", "demo", "feature", "a table of all parts")
    machine("add", "demo", "sharing", "needs a private folder")
    assert "settle each one first" in machine("finish", "demo", ok=False)
    machine("set", "demo", "T1", "T2", "T3", "confirmed", "--evidence", "x.py:3")
    machine("set", "demo", "T1", "shipped", "--version", "1.2.0", "--pr", "https://x/1")
    machine("set", "demo", "T2", "dropped", "--why", "no, too much")
    machine("measure", "demo", "failures", 4, "--how", "per 100 uses")
    out = machine("finish", "demo")
    assert "Still waiting for the user's decision:" in out and "T3" in out

    out = machine("begin", "demo@market")
    assert "run 2 of demo at version 1.1.0, quick" in out
    shipped, rest = out.split("OPEN from before")
    opened, settled = rest.split("SETTLED")
    assert "T1 shipped" in shipped and "1.2.0" in shipped and "T3 confirmed" in opened
    assert "T2 dropped" in settled and "no, too much" in settled and "failures: 4  (per 100 uses)" in settled
    assert "before: 4" in machine("measure", "demo", "failures", 1, "--how", "per 100 uses")
    assert "not comparable" in machine("measure", "demo", "failures", 1, "--how", "per day")


def test_begin_goes_on_with_an_open_run(machine):
    machine("begin", "demo")
    assert "run 1, full, is still open" in machine("begin", "demo")
    assert "run 1 quick" not in machine("status", "demo")


def test_a_sweep_leaves_the_sessions_it_read_to_the_runs_that_look_for_something_else(machine):
    def begin(*args):
        out = machine("begin", "demo", *args)
        machine("finish", "demo")
        return out.splitlines()[0], out.split("since ")[1].split()[0]

    long_ago = (NOW - timedelta(days=40)).isoformat(timespec="seconds")
    assert begin("--only", "bugs", "--since", long_ago) == ("run 1 of demo at version 1.1.0, full sweep for bugs", long_ago)
    ran, bugs_since = begin("--only", "bugs")
    assert ran.endswith("quick sweep for bugs") and bugs_since >= NOW.isoformat(timespec="seconds")
    ran, features_since = begin("--only", "features")
    assert ran.endswith("full sweep for features") and features_since < bugs_since
    assert begin()[0].endswith("1.1.0, full")                                 # neither sweep was a whole run


def test_a_sweep_after_a_whole_run_starts_from_that_run(machine):
    machine("begin", "demo")
    machine("finish", "demo")
    assert "run 2 of demo at version 1.1.0, quick sweep for bugs" in machine("begin", "demo", "--only", "bugs")


def test_a_sweep_does_not_go_on_with_a_run_of_another_kind(machine):
    machine("begin", "demo")
    assert "run 1, full, is still open" in machine("begin", "demo", "--only", "bugs", ok=False)


def test_add_refuses_what_is_recorded_unless_told_it_is_new(machine):
    machine("begin", "demo")
    machine("add", "demo", "feature", "Show a table of all parts")
    machine("set", "demo", "T1", "dropped", "--why", "not needed")
    out = machine("add", "demo", "feature", "a table that shows all the parts", ok=False)
    assert "T1 dropped" in out and "not needed" in out
    assert "T2 found" in machine("add", "demo", "feature", "a table that shows all the parts", "--new")


@pytest.mark.parametrize("status,need", [("confirmed", "evidence"), ("dropped", "why"), ("approved", "why"), ("shipped", "version"),
                                         ("works", "evidence"), ("refuted", "why")])
def test_a_status_needs_its_proof(machine, status, need):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fails")
    assert f"needs --{need}" in machine("set", "demo", "T1", status, ok=False)
    assert "T1 found" in machine("status", "demo")


def test_a_refused_change_leaves_every_item_as_it_was(machine):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fails")
    assert "no such item: T9" in machine("set", "demo", "T1", "T9", "dropped", "--why", "no", ok=False)
    assert "T1 found" in machine("status", "demo")


def test_a_decision_can_come_after_the_run(machine):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fails")
    machine("set", "demo", "T1", "confirmed", "--evidence", "x.py:1")
    machine("finish", "demo")
    machine("set", "demo", "T1", "approved", "--why", "yes")
    assert "no run is open" in machine("add", "demo", "bug", "something else", ok=False)
    out = machine("status")
    assert re.search(r"demo: run 1 closed .* now 1\.1\.0; 1 approved", out), out


def test_an_agent_that_adds_waits_for_the_one_before_it(machine):
    machine("begin", "demo")
    with open(machine.state / "demo" / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        second = subprocess.Popen([sys.executable, str(CLI), "add", "demo", "bug", "go fails"], env=machine.env, stdout=subprocess.DEVNULL)
        with pytest.raises(subprocess.TimeoutExpired):
            second.wait(1)
    assert second.wait(10) == 0
    assert "T1 found" in machine("status", "demo")


def test_a_damaged_ledger_stops_the_run_and_is_not_overwritten(machine):
    machine("begin", "demo")
    path = machine.state / "demo" / "ledger.json"
    path.write_text("{half")
    machine("begin", "demo", ok=False)
    assert path.read_text() == "{half"
