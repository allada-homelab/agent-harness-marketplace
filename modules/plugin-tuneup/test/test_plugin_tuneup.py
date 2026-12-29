import fcntl
import json
import os
import re
import subprocess
import sys
import time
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
        self.write(old / ".claude-plugin/plugin.json", json.dumps({"name": "demo", "version": "1.0.0"}))
        for folder, days in ((old, 9), (self.demo, 4)):   # Claude Code writes into a folder when it replaces that version
            os.utime(folder / ".claude-plugin/plugin.json", ((NOW - timedelta(days=days)).timestamp(),) * 2)
        self.install({"demo@market": self.demo, "helper@market": self.cache / "helper/2.0.0"})
        (self.config / "projects/p").mkdir(parents=True)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def install(self, plugins):
        self.write(self.config / "plugins/installed_plugins.json", json.dumps(
            {"plugins": {k: [{"installPath": str(v), "lastUpdated": "2026"}] for k, v in plugins.items()}}))

    def session(self, name, *rows, ran_in="p", **every):
        self.write(self.config / "projects" / ran_in / f"{name}.jsonl", "".join(json.dumps(r | every) + "\n" for r in rows))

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


def test_a_folder_that_is_no_claude_plugin_still_has_a_version(machine, tmp_path):
    machine.write(tmp_path / "gadget/plugin.json", json.dumps({"version": "3.2.1"}))
    assert "gadget 3.2.1" in machine("show", tmp_path / "gadget")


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


def test_show_leaves_out_the_variables_a_skill_sets_itself(machine):
    machine.write(machine.demo / "skills/demo/run.sh", 'WHERE=/x\necho "$WHERE" "$HOME" "$TOKEN_FILE"\nLIMIT="${LIMIT:-5}"\nfor PART in a b; do echo "$PART"; done\n')
    out = machine("show", "demo")
    assert "environment variable: TOKEN_FILE" in out and "environment variable: LIMIT" in out, out
    assert "WHERE" not in out and "PART" not in out and "variable: HOME" not in out, out


def test_show_keeps_a_variable_that_is_asked_for_before_it_is_set(machine):
    machine.write(machine.demo / "skills/demo/run.sh", 'if [ -z "$GITHUB_TOKEN" ]; then GITHUB_TOKEN=x; fi\n[ -n "$REPORT_DIR" ] || REPORT_DIR=/tmp\necho "${WORK_FOLDER:-}"\nOWN_NAME=1\nput PUT_NAME "$x"\n')
    machine.write(machine.demo / "skills/demo/notes.md", "export LINEAR_KEY=<your key>\nWORK_FOLDER=/x run\nPAGE_NAME=/x\necho $PAGE_NAME $OWN_NAME $PUT_NAME $LINEAR_KEY\n")
    out = machine("show", "demo")
    for name in ("GITHUB_TOKEN", "REPORT_DIR", "WORK_FOLDER", "LINEAR_KEY"):
        assert f"environment variable: {name}" in out, out
    assert not any(name in out for name in ("OWN_NAME", "PAGE_NAME", "PUT_NAME")), out


def test_show_finds_a_slack_channel_and_leaves_out_every_test(machine):
    machine.write(machine.demo / "skills/demo/notes.md", "Read the channel C0B9ACQ0XYZ first.\n")
    machine.write(machine.demo / "skills/demo/test.sh", "jq . x\n")
    out = machine("show", "demo")
    assert "a Slack channel or person: C0B9ACQ0XYZ" in out and "test.sh" not in out, out


def test_a_skill_can_be_named_as_claude_code_names_it(machine):
    assert "skill other" in machine("show", "demo:other")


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


def test_evidence_counts_every_command_of_a_call(machine):
    machine.session("s", call("1", ago(days=1), command=f"demo go && demo stop; {machine.demo}/skills/other/x.sh; demo go"),
                    result("1", ago(days=1), "Exit code 1\nwent\nx.sh: no such part"))
    out = machine("evidence", "demo")
    assert "1 uses in 1 sessions" in out and "uses: demo go 2, demo stop 1, other/x.sh 1" in out, out
    assert "demo go + demo stop + other/x.sh: Exit code 1: x.sh: no such part" in out, out
    assert "uses: other/x.sh 1 " in machine("evidence", "demo/other")


def test_evidence_does_not_take_a_call_that_never_ran_for_a_failure(machine):
    said = ["PreToolUse:Bash hook error: [command hook 2]: other-guard: no sleep here", "The user doesn't want to proceed with this tool use.",
            "Permission for this action was denied", 'Working directory "/x" no longer exists, so this command was not run.']
    machine.session("s", *(row for n, text in enumerate(said) for row in (call(n, ago(days=1), command="demo go"), result(n, ago(days=1), text))),
                    call("a", ago(days=1), command="demo go"), result("a", ago(days=1), "Exit code 1\ndemo: Permission for x is missing"),
                    call("b", ago(days=1), name="Skill", skill="demo:other"), result("b", ago(days=1), "<tool_use_error>This call has not run"),
                    call("c", ago(days=1), name="Skill", skill="demo:other"), result("c", ago(days=1), "no such file"))
    out = machine("evidence", "demo")
    assert "1.1.0?: 7, 2, 0, 1" in out, out
    failed, stopped = out.split("failures (a non-zero")[1].split("stopped by a hook")
    assert "Permission for x is missing" in failed and "no such file" in failed and "other-guard" not in failed, out
    assert "(5)" in stopped and "demo go: PreToolUse:Bash hook error: [command hook N]: other-guard: no sleep here" in stopped, out


@pytest.mark.parametrize(("command", "said", "own"), [
    ("demo go", "Exit code 1\n", True),
    ("cd /x && demo go 2>&1 | tail -3 2>/dev/null", "Exit code 2\nthe part is locked", True),
    ("for p in a b; do echo $p; demo go $p | cut -d, -f1 | head -n 4; done", "Exit code 2\nno part b", True),
    ("demo go | grep -v hint | tail -4", "Exit code 2\nthe part is locked", True),            # grep ends with 1 when nothing matches
    ("demo go > log 2>&1; rc=$?; tail -5 log; echo rc=$rc; exit $rc", "Exit code 2\nrc=2", True),
    ("demo go > log 2>&1; echo rc=$?; tail -1 log; ls /x", "Exit code 1\nrc=2\nls: /x: No such file or directory", True),
    ("(cd /a && demo go) 2>&1 | tail -3", "Exit code 2\nthe part is locked", True),
    ("demo go 2>&1 | grep -v hint | tail -4", "Exit code 1\nthe part is locked", True),       # grep passed a line on, so the 1 is not its
    ("demo go | grep -v hint", "Exit code 1\n", False),
    ("demo go; rc=$?; ls /x; echo rc=$rc; ls /y", "Exit code 1\nrc=2\nls: /y: No such file or directory", True),
    ("demo go; ls /x", "Exit code 1\n/a/demo: line 3: jq: command not found\nls: /x: No such file or directory", True),
    ("demo go; ls /x", "Exit code 1\ndemo: refusing to go\nls: /x: No such file or directory", True),
    ("demo go; ls /x", 'Exit code 1\nTraceback (most recent call last):\n  File "/a/demo/1.1.0/x.py", line 2, in go\nls: /x: No such file or directory', True),
    ("demo go; ls /x", "Exit code 1\ndemo: went, next one in 60s\nls: /x: No such file or directory", False),
    ("demo go > log 2>&1; echo rc=$?; ls /x", "Exit code 1\nrc=0\nls: /x: No such file or directory", False),
    ("demo go; gh pr checks 1 | awk '{print $1}'", "Exit code 8\npending", False),
    ("demo go | grep part", "Exit code 1\n", False),
    ("demo go; tail -5 /x", "Exit code 1\ntail: /x: No such file or directory", False),
    ("demo go; python3 - <<'E'\nimport x\nE", 'Exit code 1\n  File "<stdin>", line 1, in <module>', False),
    ("demo list | head -3", "Exit code 141\na\nb\nc", False),                                  # head had enough
])
def test_evidence_counts_a_failure_only_when_the_call_tells_that_it_is_the_plugins(machine, command, said, own):
    machine.session("s", call("1", ago(days=1), command=command), result("1", ago(days=1), said))
    out = machine("evidence", "demo")
    assert f"  1.1.0?: 1, {int(own)}, 0, 1" in out and ("failures (a non-zero" in out) == own, out
    assert ("not counted as failures (1):\n  1x in 1 session(s) demo" in out) != own, out


@pytest.mark.parametrize(("command", "said", "failures"), [
    ("demo go > log 2>&1; echo rc=$?; tail -1 log", "rc=2\nthe part is locked", 1),
    ("demo go > log 2>&1; rc=$?; tail -1 log; echo \"rc=$rc\"", "the part is locked\nrc=2", 1),
    ("demo go | tail -1; echo rc=${PIPESTATUS[0]}", "the part is locked\nrc=2", 1),
    ('for p in a b; do demo go $p; echo "$p rc=$?"; done', "a rc=0\nb rc=2", 1),
    ('for p in "a 1" "b 2"; do demo go $p; echo "$p rc=$?"; done', "a 1 rc=0\nb 2 rc=2", 1),
    ("run() { demo go; local rc=$?; ls /x; echo rc=$rc; }; run", "rc=2", 1),
    ("for l in 211; do demo go $l; echo $l=$?; done", "211=0", 0),
    ("for p in 17 18; do demo go $p; echo $p $?; done", "ended with code 12\n17 0\n18 0", 0),
    ("demo go; a=$?; ls /x; b=$?; echo $a $b", "0 1", 0),
    ("demo go; echo rc=$?; ls /x; echo rc=$?", "rc=0\nrc=1", 0),
    ("demo go | grep part; echo rc=$?", "rc=1", 0),                                            # grep found nothing
    ("demo go; echo rc=$?", "rc=0", 0),
])
def test_evidence_counts_a_failure_that_the_end_of_the_call_hides(machine, command, said, failures):
    machine.session("s", call("1", ago(days=1), command=command), result("1", ago(days=1), said, bad=False))
    assert f"  1.1.0?: 1, {failures}, 0, 1" in machine("evidence", "demo")


@pytest.mark.parametrize(("command", "end", "failures"), [
    ("demo go", "failed with exit code 2", 1),
    ("demo go", "completed (exit code 0)", 0),
    ("demo go; ls /x", "failed with exit code 1", 0),
])
def test_evidence_counts_a_failure_in_the_background(machine, command, end, failures):
    note = f'<task-notification>\n<tool-use-id>1</tool-use-id>\n<summary>Background command "exit code 9" {end}</summary>\n</task-notification>'
    machine.session("s", call("1", ago(days=1), command=command, run_in_background=True),
                    result("1", ago(days=1), "Command running in background with ID: b1", bad=False),
                    {"type": "attachment", "timestamp": ago(hours=1), "attachment": {"type": "queued_command", "prompt": note}})
    assert f"  1.1.0?: 1, {failures}, 0, 1" in machine("evidence", "demo")


def test_evidence_takes_the_version_a_session_names(machine):
    machine.session("s", call("1", ago(days=1), command=f"python3 {machine.cache}/demo/1.0.0/bin/demo go"))
    assert "  1.0.0: 1, 0, 0, 1" in machine("evidence", "demo")


def test_evidence_says_when_a_session_is_older_than_every_kept_version(machine):
    machine.session("s", call("1", ago(days=12), command="demo go"))
    assert "  before 1.0.0: 1, 0, 0, 1" in machine("evidence", "demo")


def versions(out):
    """{version: how many uses} of the table that evidence prints"""
    return {v: int(n) for v, n in re.findall(r"^  (\S+): (\d+), \d+, \d+, \d+$", out, re.M)}


def test_evidence_gives_a_subagent_the_version_of_its_session(machine):
    machine.session("s", typed("go", ago(days=6), "a"),                         # 1.0.0 was installed then, 1.1.0 came two days later
                    result("0", ago(days=3), "x.md: type <command-name>/reload-plugins</command-name>", bad=False))   # read, not typed
    machine.session("agent-1", call("1", ago(days=1), command="demo go"), ran_in="p/s/subagents")
    machine.session("agent-2", call("2", ago(days=1), command="demo go"), ran_in="p/s/subagents")
    machine.session("agent-3", call("3", ago(days=1), command="demo go"), ran_in="p/lost/subagents")
    assert versions(machine("evidence", "demo")) == {"1.0.0?": 2, "1.1.0?": 1}   # the last one's session is not there any more


@pytest.mark.parametrize("row", [typed("<command-name>/reload-plugins</command-name>\n<command-args></command-args>", ago(days=3), "r"),
                                 {"type": "attachment", "uuid": "r", "timestamp": ago(days=3), "attachment": {
                                     "type": "hook_success", "hookName": "SessionStart:resume", "command": "x", "stdout": "hi"}}])
def test_evidence_follows_a_session_that_loads_its_plugins_again(machine, row):
    said = typed(f"Base directory for this skill: {machine.cache}/demo/1.0.0/skills/demo\n\nRun it.", ago(days=6), "b") | {"isMeta": True}
    machine.session("s", said, call("1", ago(days=5), command="demo go"), row, call("2", ago(days=2), command="demo go"))
    machine.session("agent-1", call("3", ago(days=5), command="demo go"), call("4", ago(days=2), command="demo go"), ran_in="p/s/subagents")
    assert versions(machine("evidence", "demo")) == {"1.0.0": 1, "1.0.0?": 1, "1.1.0?": 2}


@pytest.mark.parametrize(("rows", "found"), [
    ([typed("go on", ago(days=3), "t")], {"1.0.0": 1, "1.1.0?": 1}),
    ([{"type": "user", "timestamp": ago(days=3), "message": {"content": [{"type": "tool_result", "tool_use_id": "x", "content": "lost"}]}},   # an answer to a turn that was cut off
      typed("go on", ago(days=3), "t")], {"1.0.0": 1, "1.1.0?": 1}),
    ([{"type": "system", "subtype": "local_command", "timestamp": ago(days=3), "content": "/fork"}, typed("go on", ago(days=3), "t")], {"1.0.0": 2}),   # still the same process
])
def test_evidence_sees_a_resume_in_a_setup_without_hooks(machine, rows, found):
    said = typed(f"Base directory for this skill: {machine.cache}/demo/1.0.0/skills/demo\n\nRun it.", ago(days=6), "b") | {"isMeta": True}
    machine.session("s", said, call("1", ago(days=5), command="demo go"), {"type": "cost-state", "totalCostUSD": 1}, *rows, call("2", ago(days=2), command="demo go"))
    assert versions(machine("evidence", "demo")) == found


def test_evidence_does_not_take_a_version_that_is_only_read_or_run_once_for_the_sessions(machine):
    machine.session("s", call("1", ago(days=1), command=f"ls {machine.cache}/demo/1.0.0/; demo go"),
                    call("2", ago(days=1), command=f"{machine.cache}/demo/1.0.0/bin/demo go"), call("3", ago(days=1), command="demo go"))
    assert versions(machine("evidence", "demo")) == {"1.0.0": 1, "1.1.0?": 2}


@pytest.mark.parametrize("command", [
    "{root}/skills/demo/scripts/go.sh now", "cd /x && timeout 60 {root}/skills/demo/scripts/go.sh now", "bash -x '{root}/skills/demo/scripts/go.sh' now",
    'S={root}/skills/demo; "$S"/scripts/go.sh now', 'S={root}; PATH="$S/bin:$PATH" {root}/skills/demo/scripts/go.sh now', "A={root}/skills; B=$A/demo/scripts/go.sh; ${{B}} now", 'P="bash {root}/skills/demo/scripts/go.sh"; $P now',
    "R=$HOME/.claude/plugins/cache/m/demo/1.1.0; python3 $R/skills/demo/scripts/go.sh now", "python3.12 {root}/skills/demo/scripts/go.sh now",
    "uv run --with pyyaml --python 3.12 {root}/skills/demo/scripts/go.sh now", "/usr/bin/env A=1 {root}/skills/demo/scripts/go.sh now",
    "if ! {root}/skills/demo/scripts/go.sh now; then echo no; fi", "sleep 1\ntimeout -k 5 60 {root}/skills/demo/scripts/go.sh now",
    "bash -euo pipefail -c '{root}/skills/demo/scripts/go.sh now'", 'out="$({root}/skills/demo/scripts/go.sh now)"', "ls | xargs {root}/skills/demo/scripts/go.sh now",
    "bash <<'EOF'\n{root}/skills/demo/scripts/go.sh now\nEOF", "echo it\\'s; {root}/skills/demo/scripts/go.sh now", "direnv exec . {root}/skills/demo/scripts/go.sh now",
    "{market}/x/demo/skills/demo/scripts/go.sh now", "eval \"$({root}/skills/demo/scripts/go.sh now)\"",
    "python3 -I {root}/skills/demo/scripts/go.sh now", ". {root}/skills/demo/scripts/go.sh now", 'echo "a `{root}/skills/demo/scripts/go.sh now` b"', "(cd /x && {root}/skills/demo/scripts/go.sh now)",
    "cd {root}/skills/demo && uv run --script scripts/go.sh now", "cd {root}; cd skills/demo/scripts; ./go.sh now", "cd {root}/skills/other && ../demo/scripts/go.sh now",
    "f(){{ echo; }}; {root}/skills/demo/scripts/go.sh now", "f()echo; {root}/skills/demo/scripts/go.sh now", "cat <<\\EOF-1\nit's\nEOF-1\n{root}/skills/demo/scripts/go.sh now", 'cat <<< "x"; {root}/skills/demo/scripts/go.sh now',
    "echo $((1<<2)); {root}/skills/demo/scripts/go.sh now", 'U="a \\"b\\""; echo "$U"; {root}/skills/demo/scripts/go.sh now', "case $1 in x) {root}/skills/demo/scripts/go.sh now;; esac"])
def test_evidence_counts_a_script_however_it_is_started(machine, command):
    machine.session("s", call("1", ago(days=1), command=command.format(root=machine.demo, market=machine.config / "plugins/marketplaces/m")))
    for target in ("demo", "demo/demo"):
        assert "uses: demo/go.sh now 1" in machine("evidence", target)


@pytest.mark.parametrize("command", ["cat {root}/skills/demo/SKILL.md", "S={root}/skills/demo; ls $S", "cd {root}/skills/demo", "cd {root}/skills/demo && ls scripts/go.sh && grep -n x SKILL.md", "cd {root} && /x/go.sh; ~/go.sh; cd /x && ./go.sh", "grep -n x {root}/bin/demo",
                                     "cat \\\n{root}/skills/demo/SKILL.md", "python3 -c 'print(open(\"{root}/skills/demo/SKILL.md\").read())'",
                                     "bash -n {root}/skills/demo/scripts/go.sh", "git commit -m 'say if demo is there\ndemo go'", "command -v demo", "which demo",
                                     "cat > x.md <<'EOF'\ndemo go\nEOF", "python3 - {root}/skills/demo/scripts/go.sh", "ls   # demo go; demo go",
                                     "cat $(echo a) {root}/skills/demo/SKILL.md", "grep -l x $(git ls-files) demo go", 'echo "$(git rev-parse HEAD) demo is slow"', 'git commit -m "$(date) demo fails; demo go"',
                                     "A=(demo helper)", "A=(\ndemo\nhelper\n)", "case $1 in x) y;; demo) z;; esac", "cat > run.sh <<'E'\ndemo go\nE = x\ndemo go\nE", "tee x.sh <<EOF-1\ndemo go\nEOF-1", "node --check {root}/skills/demo/scripts/go.sh",
                                     "git commit -m \"$(cat <<'EOF'\ndemo go\nEOF\n)\""])
def test_evidence_does_not_count_reading_the_plugin(machine, command):
    machine.session("s", call("1", ago(days=1), command=command.format(root=machine.demo)))
    assert "0 uses in 0 sessions" in machine("evidence", "demo")


def test_evidence_counts_a_script_that_imports_one_of_the_plugins(machine):
    machine.session("s", call("1", ago(days=1), command=f"cat > x.mjs <<'EOF'\nimport {{ a }} from '{machine.demo}/skills/demo/scripts/lib.mjs'\nEOF"))
    assert "uses: demo/lib.mjs 1" in machine("evidence", "demo")


def test_evidence_tells_a_schedule_from_the_user(machine):
    machine.session("s", typed("<command-name>/demo:other</command-name>", ago(days=1), "a") | {"wakeupSource": "schedule_wakeup", "turnOrigin": "scheduled"},
                    typed("<command-name>/demo:other</command-name>", ago(days=1), "b") | {"turnOrigin": "human"})
    out = machine("evidence", "demo")
    assert "2 uses" in out and "not by a person: 1 of these" in out and "names it (1," in out, out


def test_evidence_counts_a_command_the_user_typed(machine):
    said = "<command-message>demo:other</command-message>\n<command-name>/demo:other</command-name>\n<command-args>all of it</command-args>"
    machine.session("s", typed(said, ago(days=1), "a"))
    out = machine("evidence", "demo/other")
    assert "1 uses in 1 sessions" in out and "uses: demo:other 1" in out and "./p/s.jsonl: /demo:other all of it" in out, out
    assert "0 uses" in machine("evidence", "demo/demo")


def test_evidence_does_not_take_a_longer_name_for_the_skill(machine):
    machine.session("s", call("1", ago(days=1), name="Agent", subagent_type="demo:other-reader"))
    assert "0 uses" in machine("evidence", "demo/other") and "1 uses" in machine("evidence", "demo")


def test_evidence_tells_tests_and_scripts_from_the_user(machine):
    row = call("1", ago(days=1), command="demo go")
    machine.session("test", row, ran_in="-private-tmp-x", entrypoint="sdk-cli")
    machine.session("test2", call("9", ago(days=1), command="demo go"), ran_in="-private-tmp")
    machine.session("scripted", call("2", ago(days=1), command="demo go"), typed("use demo, says a script", ago(days=1), "a"), entrypoint="sdk-cli")
    machine.session("real", call("3", ago(days=1), command="demo go"), typed("use demo, says the user", ago(days=1), "b"), entrypoint="cli", promptSource="typed")
    machine.session("told", typed("demo is done, says the harness", ago(days=1), "c"), entrypoint="cli", promptSource="system")
    out = machine("evidence", "demo")
    assert "2 uses in 2 sessions" in out and "were tests: 2 sessions" in out, out
    assert "judge whether they are real use: 1 sessions, scripted" in out
    assert "says the user" in out and "says a script" not in out and "says the harness" not in out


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


def test_evidence_knows_a_hook_by_its_script_and_gives_its_time(machine):
    def spoke(ident, script):
        return {"type": "attachment", "uuid": ident, "timestamp": ago(days=1), "attachment": {
            "type": "hook_success", "hookName": "PostToolUse:Edit", "command": f"python3 /x/hooks/{script}", "content": "looked at it", "durationMs": 40}}
    machine.session("s", spoke("a", "guard.py"), spoke("b", "someone_elses.py"))
    out = machine("evidence", "demo")
    assert "1x in 1 session(s) PostToolUse:Edit said: looked at it" in out and "known for 1: 40 ms" in out, out


def test_evidence_knows_a_hook_by_words_with_something_filled_in(machine):
    machine.write(machine.demo / "hooks/hooks.json", json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "${CLAUDE_PLUGIN_ROOT}/hooks/stale.sh"}]}]}}))
    machine.write(machine.demo / "hooks/stale.sh", 'echo "demo $newest is installed; this session loaded $(basename "$root")"\n')
    machine.session("s", {"type": "attachment", "uuid": "a", "timestamp": ago(days=1), "attachment": {
        "type": "hook_additional_context", "hookName": "Stop", "content": ["demo 1.1.0 is installed; this session loaded 1.0.0"]}})
    assert "Stop said: demo N.N.N is installed; this session loaded N.N.N" in machine("evidence", "demo")


def test_evidence_does_not_take_what_others_say_about_the_plugin_for_its_own(machine):
    def said(ident, kind="hook_additional_context", **what):
        return {"type": "attachment", "uuid": ident, "timestamp": ago(days=1), "attachment": {"type": kind, "hookName": "SessionStart", "toolUseID": ident} | what}
    edit = "print('this command would remove the whole build, so say which part')"
    machine.session("s", said("a", content=["board: two sessions are open. demo: a session about it"]),
                    said("b", content=["board: hello. demo: busy", "demo: 3 parts are old"]),
                    said("c", "hook_success", stdout=json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {"command": edit}}})),
                    call("1", ago(days=1), command="ls"), result("1", ago(days=1), "PreToolUse:Bash hook error: [command hook 4]: other: no. Ask demo: it knows"))
    out = machine("evidence", "demo")
    assert "its hooks acted 1 times in 1" in out and "SessionStart said: demo: N parts are old" in out, out


def test_evidence_shows_a_denial_and_what_the_agent_did_next(machine):
    said = "PreToolUse:Bash hook error: this command would remove the whole build, so say which part"
    def blocked(name, *after, when=1):
        machine.session(name, call(name, ago(days=when), command="rm -r out"), result(name, ago(days=when), said), *after)
    blocked("s1", call("a", ago(days=1), command="rm -r out"))
    blocked("s2", call("b", ago(days=1), command="rm -r out/tmp"))
    blocked("s3", call("c", ago(days=1), name="Write", file_path="x"))
    blocked("s4", typed("never mind", ago(days=1), "t"), call("d", ago(days=1), command="ls"))
    out = machine("evidence", "demo")
    assert "4x in 4 session(s) PreToolUse:Bash blocked: this command would remove" in out, out
    then, = re.findall("then: (.*)", out)
    assert sorted(then.split(", ")) == ["Bash 1", "Write 1", "nothing more in that turn 1", "the same call again 1"]


def test_evidence_does_not_take_the_blocked_call_for_what_came_next(machine):
    said = "PreToolUse:Bash hook error: this command would remove the whole build, so say which part"
    machine.session("s", result("1", ago(days=1), said), call("1", ago(days=1), command="rm -r out"), call("2", ago(days=1), name="Read", file_path="x"))
    assert "then: Read 1" in machine("evidence", "demo")


def test_evidence_does_not_take_a_call_made_at_the_same_time_for_what_came_next(machine):
    both = [call("1", ago(days=1), command="rm -r out"), call("2", ago(days=1), command="ls")]
    for row in both:
        row["message"]["id"] = "m1"
    machine.session("s", both[0], result("1", ago(days=1), "PreToolUse:Bash hook error: this command would remove the whole build, so say which part"),
                    both[1], call("3", ago(days=1), name="Read", file_path="x"))
    assert "then: Read 1" in machine("evidence", "demo")


def test_evidence_goes_past_a_message_of_the_harness_to_what_came_next(machine):
    said = "PreToolUse:Bash hook error: this command would remove the whole build, so say which part"
    machine.session("s", call("1", ago(days=1), command="rm -r out"), result("1", ago(days=1), said),
                    typed("<task-notification>done</task-notification>", ago(days=1), "a") | {"promptSource": "system"}, call("2", ago(days=1), name="Read", file_path="x"))
    assert "then: Read 1" in machine("evidence", "demo")


def test_evidence_says_what_is_wrong_with_a_pattern(machine):
    assert "no regular expression" in machine("evidence", "demo", "--instead", "(", ok=False)


def test_evidence_for_one_skill_says_where_the_hooks_are(machine):
    out = machine("evidence", "demo/other")
    assert "`evidence demo`" in out and "hooks acted" not in out


def test_evidence_finds_the_job_done_without_the_plugin(machine):
    machine.session("s1", call("1", ago(days=1), command="make it --by hand"))
    machine.session("s2", call("2", ago(days=1), command="cd x; make it"), call("3", ago(days=1), command="demo go"))
    out = machine("evidence", "demo", "--instead", r"\bmake it\b")
    assert "without the plugin: 2 in 2 sessions, 1 of which never used it" in out, out
    assert "without the plugin" not in machine("evidence", "demo")


def test_evidence_finds_the_job_done_with_another_tool(machine):
    machine.session("s", call("1", ago(days=1), name="mcp__chat__read_channel", channel="x"), call("2", ago(days=1), name="Write", content="read_channel"))
    assert "without the plugin: 1 in 1 sessions" in machine("evidence", "demo", "--instead", "__read_channel")


def test_evidence_shows_what_the_user_typed_next(machine):
    def midturn(words, when, ident, kind="human"):
        return {"type": "attachment", "uuid": ident, "timestamp": when,
                "attachment": {"type": "queued_command", "prompt": words, "origin": {"kind": kind}}}
    machine.session("s",
        typed("build it", ago(days=2), "a"), call("1", ago(days=2), command="demo go"), typed("[Request interrupted by user for tool use]", ago(days=2), "b"),
        typed("only the last two", ago(days=2), "c"), typed("thanks", ago(days=2), "d"),
        call("2", ago(days=1), command="demo go"), midturn("an agent is done", ago(days=1), "e", "peer"),
        midturn([{"type": "text", "text": "faster please"}], ago(days=1), "f"), midturn("and use demo again", ago(days=1), "g"))
    named, after = machine("evidence", "demo").split("what the user typed that names it (1, newest 20):")[1].split("what the user typed next")
    assert "and use demo again" in named
    assert "that used it (2, newest 20)" in after and "(stopped it) only the last two" in after and "faster please" in after, after
    assert not any(x in after for x in ("build it", "thanks", "an agent is done"))


def test_evidence_takes_a_paste_and_a_message_from_another_client_for_the_users(machine):
    pasted = typed("<pasted_content id=1>demo is slow</pasted_content>", ago(days=1), "a") | {"promptSource": "typed", "turnOrigin": "human"}
    remote = typed("demo from my phone", ago(days=1), "b") | {"promptSource": "sdk", "turnOrigin": "human"}
    machine.session("s", pasted, remote, typed("<system-reminder>demo</system-reminder>", ago(days=1), "c"), entrypoint="cli")
    assert "that names it (2, newest 20)" in machine("evidence", "demo")


def test_a_very_long_command_is_read_quickly(machine):
    machine.session("s", call("1", ago(days=1), command=f"echo {'a b' * 30_000}; demo go"))
    started = time.monotonic()
    assert "1 uses in 1 sessions" in machine("evidence", "demo")
    assert time.monotonic() - started < 10


def test_evidence_does_not_take_the_next_command_for_a_part_of_the_first(machine):
    machine.session("s", call("1", ago(days=1), command=f"{machine.demo}/skills/demo/run.sh; echo done"), call("2", ago(days=1), command=f"{machine.demo}/skills/demo/run.sh | grep x"))
    assert "uses: demo/run.sh 2" in machine("evidence", "demo")


def test_evidence_about_itself_leaves_out_only_the_work_on_itself(machine):
    own = machine.cache / "plugin-tuneup/0.1.0"
    machine.write(own / "bin/plugin-tuneup", "#!/bin/sh\n")
    machine.install({"demo@market": machine.demo, "plugin-tuneup@market": own})
    machine.session("s", call("1", ago(days=1), command="plugin-tuneup begin demo"))
    machine.session("self", call("2", ago(days=1), command="plugin-tuneup begin plugin-tuneup"))
    assert "1 uses in 1 sessions" in machine("evidence", "plugin-tuneup")


def test_evidence_leaves_out_its_own_runs_and_excluded_sessions(machine):
    machine.session("tuning", call("1", ago(days=1), command="T=/x/plugin-tuneup; $T begin demo"), call("2", ago(days=1), command="demo go"))
    machine.session("s3", call("3", ago(days=1), command="demo go"))
    assert "1 uses in 1 sessions" in machine("evidence", "demo")
    out = machine("evidence", "demo", "--exclude", "s3")
    assert "0 uses in 0 sessions" in out and "s3, tuning" in out


def test_evidence_keeps_a_session_that_only_records_what_was_decided(machine):
    machine.session("s", call("1", ago(days=1), command="plugin-tuneup set demo T1 shipped --version 1.2.0; plugin-tuneup finish demo"),
                    call("2", ago(days=1), command="demo go"), call("3", ago(days=1), command="notes add 'plugin-tuneup is next; begin demo later'"))
    assert "1 uses in 1 sessions" in machine("evidence", "demo")


def test_evidence_leaves_out_of_a_session_only_the_time_of_the_run_and_who_helped_with_it(machine):
    go = {"command": "demo go"}
    machine.session("s", call("1", ago(hours=9), **go), typed("demo is slow", ago(hours=9), "a"), call("2", ago(hours=8), command="plugin-tuneup begin demo"),
                    call("2b", ago(hours=7.5), command="plugin-tuneup begin demo"), call("3", ago(hours=7), **go), typed("demo again", ago(hours=7), "b"), call("4", ago(hours=6), command="plugin-tuneup finish demo"),
                    call("5", ago(hours=5), **go), call("6", ago(hours=4), command="plugin-tuneup finish demo"))   # of a run that a subagent began
    for n, (hours, words) in enumerate([(9, "build it, with demo"), (7, "read the code of demo"), (7, "build something else"), (5, "build it, with demo")]):
        machine.session(f"agent-{n}", typed(words, ago(hours=hours), f"t{n}"), call(f"a{n}", ago(hours=hours - 1), **go), ran_in="p/s/subagents")
    out = machine("evidence", "demo")
    assert ": 5 uses in 1 sessions" in out and "demo is slow" in out and "demo again" not in out, out   # 1, 5 and the agents 0, 2 and 3
    assert f"excluded: agent-1, s from {ago(hours=8)[:16]} to {ago(hours=6)[:16]}\n" in out, out
    assert ": 3 uses in 1 sessions" in machine("evidence", "demo", "--since", ago(hours=7, minutes=30).replace("Z", "+00:00")), "a run that began before that time is still one"   # 5, 2 and 3
    machine.session("s", call("1", ago(hours=9), **go), call("2", ago(hours=8), command="plugin-tuneup begin demo"), call("3", ago(hours=2), **go))
    assert f"s from {ago(hours=8)[:16]} on\n" in machine("evidence", "demo")
    machine.session("a-continued", call("3", ago(hours=2), **go))   # repeats the end of the other file, without its `begin`
    assert ": 3 uses in 1 sessions" in machine("evidence", "demo")   # 1 and the agents 0 and 2


def test_evidence_leaves_out_a_subagent_that_ran_this_skill_and_not_the_ones_beside_it(machine):
    machine.session("s", call("1", ago(days=1), command="demo go"))
    machine.session("agent-1", call("2", ago(days=1), command="plugin-tuneup begin demo --only bugs"), call("3", ago(days=1), command="demo go"), ran_in="p/s/subagents")
    machine.session("agent-2", call("4", ago(days=1), command="demo go"), ran_in="p/s/subagents")
    out = machine("evidence", "demo")
    assert "2 uses in 1 sessions" in out and "excluded: agent-1\n" in out, out
    assert "1 uses in 1 sessions" in machine("evidence", "demo", "--exclude", "agent-2")
    assert "0 uses" in machine("evidence", "demo", "--exclude", "s")


@pytest.mark.parametrize(("command", "uses"), [
    ('for p in helper demo; do plugin-tuneup begin "$p" --only bugs; done', 0),
    ('ALL="helper demo/other"\nfor p in $ALL\ndo\n  plugin-tuneup begin ${p}\ndone', 0),
    ("for p in helper demo; do plugin-tuneup status $p; done; for p in helper; do plugin-tuneup begin $p; done", 1),
    ('T(){ python3 /x/tuneup.py "$@"; }; T begin demo', 0),
    ('function tune {\n  plugin-tuneup $@ 2>&1 | head -5\n}\ntune begin demo --only bugs', 0),
    ('T(){ plugin-tuneup "$@"; }; N(){ notes "$@"; }; N begin demo; T status demo', 1),
])
def test_evidence_leaves_out_a_run_that_a_loop_or_a_function_began(machine, command, uses):
    machine.session("s", call("1", ago(days=1), command=command), call("2", ago(days=1), command="demo go"))
    assert f": {uses} uses in" in machine("evidence", "demo")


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


def test_a_measure_from_a_version_that_counted_another_way_is_marked(machine):
    def later():   # a second run, with the measures of the first
        machine("finish", "demo")
        return machine("begin", "demo")
    machine("begin", "demo")
    machine("measure", "demo", "failures", 4, "--how", "per 100 uses")
    assert "failures: 4  (per 100 uses)" in (out := later()) and "does not compare" not in out, out
    machine("measure", "demo", "failures", 3, "--how", "per 100 uses")
    path = machine.state / "demo/ledger.json"
    data = json.loads(path.read_text())
    del data["runs"][-1]["measures"]["failures"]["counts"]   # as 0.2.1 wrote it
    path.write_text(json.dumps(data))
    assert "failures: 3  (per 100 uses)\n    taken before plugin-tuneup" in (out := later()), out
    assert "before: 3\n    taken before plugin-tuneup" in machine("measure", "demo", "failures", 1, "--how", "per 100 uses")


def test_the_only_skill_of_a_plugin_has_the_ledger_of_the_plugin(machine):
    machine.write(machine.cache / "helper/2.0.0/skills/help/SKILL.md", "---\nname: help\ndescription: helps\n---\n\nHi.\n")
    machine("begin", "helper")
    machine("add", "helper", "feature", "a table of all parts")
    machine("set", "helper", "T1", "dropped", "--why", "no, too much")
    (machine.state / "helper--help").mkdir()                            # a refused change leaves such a folder
    assert "no, too much" in machine("begin", "helper:help")
    (machine.state / "helper").rename(machine.state / "helper--help")   # one from an earlier version is still found
    assert "no, too much" in machine("begin", "helper:help")


def test_begin_on_a_plugin_names_the_ledgers_of_its_single_skills(machine):
    for target in ("demo:other", "demo:demo", "helper"):
        machine("begin", target)
    machine("add", "demo:other", "feature", "a table of all parts")
    machine("add", "demo:other", "bug", "go fails")
    machine("add", "helper", "bug", "nothing to do with it")
    machine("set", "demo:other", "T1", "dropped", "--why", "no, too much")
    out = machine("begin", "demo")
    assert "  demo/other: 1 open, 1 dropped or refuted: `plugin-tuneup status demo/other`\n" in out, out
    assert "demo/demo" not in out and "helper" not in out   # one has no items, one is another plugin
    assert "no, too much" in machine("status", "demo/other")
    assert "OTHER LEDGERS" not in machine("begin", "demo:other") + machine("begin", "helper")


def test_begin_on_a_skill_names_the_ledger_of_its_plugin(machine):
    skills = machine.cache / "helper/2.0.0/skills"
    machine.write(skills / "help/SKILL.md", "---\nname: help\ndescription: helps\n---\n\nHi.\n")
    machine("begin", "helper:help")
    machine("add", "helper:help", "feature", "a table of all parts")
    machine("set", "helper:help", "T1", "dropped", "--why", "no, too much")
    machine.write(skills / "more/SKILL.md", "---\nname: more\ndescription: helps more\n---\n\nHi.\n")   # so each skill has a ledger of its own now
    out = machine("begin", "helper:help")
    assert "run 1 of helper/help" in out and "  helper: 0 open, 1 dropped or refuted: `plugin-tuneup status helper`\n" in out, out
    assert "OTHER LEDGERS" not in machine("begin", "helper")   # the skill's has no items yet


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


def test_add_takes_a_different_finding_about_the_same_part(machine):
    machine("begin", "demo")
    machine("add", "demo", "bug", "The known-failure hint never fires on a failed command")
    assert "T2 found" in machine("add", "demo", "bug", "The known-failure hint repeats and fires on reading the skill's own docs")


def test_set_keeps_the_earlier_proof_and_words(machine):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fals", "--evidence", "x.py:1")
    machine("set", "demo", "T1", "confirmed", "--evidence", "seen in s1", "--title", "go fails")
    machine("set", "demo", "T1", "later", "--why", "not now")
    machine("set", "demo", "T1", "approved", "--why", "yes")
    out = machine("set", "demo", "T1", "approved", "--pr", "https://x/1")          # the words are there already
    assert "T1 approved [bug] go fails" in out and "why: not now | yes" in out and "evidence: x.py:1 | seen in s1" in out, out


@pytest.mark.parametrize("first, second", [("not now, no time", "no"), ("x.py:12", "x.py:1"), ("yes | no, too much", "yes")])
def test_set_never_drops_what_is_said(machine, first, second):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fails", "--evidence", "x.py:7")
    machine("set", "demo", "T1", "later", "--why", first)
    assert f"why: {first} | {second}\n" in machine("set", "demo", "T1", "dropped", "--why", second)


def test_a_fix_that_failed_is_open_again(machine):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fails", "--evidence", "x.py:7")
    machine("set", "demo", "T1", "confirmed")
    machine("set", "demo", "T1", "shipped", "--version", "1.1.0", "--pr", "https://x/1")
    assert "seen again (after https://x/1)" in machine("set", "demo", "T1", "failed", "--evidence", "seen again")
    machine("set", "demo", "T1", "confirmed")
    out = machine("finish", "demo")
    assert "BUILT" not in out and "waiting for the user" in out, out


def test_a_new_pull_request_for_a_fix_that_failed_is_shown_as_built(machine):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fails", "--evidence", "x.py:7")
    machine("set", "demo", "T1", "failed", "--evidence", "seen again")
    machine("set", "demo", "T1", "failed", "--pr", "https://x/2")
    machine("set", "demo", "T1", "failed", "--title", "go fails again")
    out = machine("finish", "demo")
    assert "BUILT" in out and "go fails again" in out and "https://x/2" in out, out


def test_a_title_belongs_to_one_item(machine):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fails", "--evidence", "x.py:7")
    machine("add", "demo", "bug", "stop hangs", "--evidence", "x.py:8")
    assert "one item" in machine("set", "demo", "T1", "T2", "confirmed", "--title", "x", ok=False)


def test_an_open_item_with_a_pull_request_is_shown_as_built(machine):
    machine("begin", "demo")
    machine("add", "demo", "bug", "go fails", "--evidence", "x.py:1")
    machine("set", "demo", "T1", "confirmed", "--pr", "https://x/1")
    for out in (machine("finish", "demo"), machine("begin", "demo")):
        assert "BUILT, NOT YET IN USE" in out and "waiting for the user" not in out and "OPEN from before" not in out, out
    machine("set", "demo", "T1", "shipped", "--version", "1.2.0")
    assert "BUILT" not in machine("begin", "demo")


def test_status_lists_what_had_no_run_by_use(machine):
    machine.write(machine.config / "settings.json", json.dumps({"enabledPlugins": {"demo@market": True, "helper@market": True}}))
    machine.session("s1", call("1", ago(days=1), command="helper-cli go"))
    machine.session("s2", call("2", ago(days=1), name="Skill", skill="demo:other"))
    machine.session("s3", typed("<command-name>/demo:other</command-name>", ago(days=1), "a"))
    machine.session("s4", call("4", ago(days=1), command=f"sleep 1; bash '{machine.demo}/skills/other/x.sh'"))
    machine.session("no1", call("5", ago(days=1), command=f"cat {machine.demo}/skills/other/SKILL.md; echo 'demo go'"), result("5", ago(days=1), "<command-name>/demo:other<"))
    machine.session("no2", call("6", ago(days=60), command="demo go"))
    machine.session("no3", call("7", ago(days=1), command="demo go"), ran_in="-private-tmp-x")
    def rows():
        return [" ".join(x.split()[:2]) for x in machine("status").split("NO RUN YET")[1].splitlines()[1:]]
    assert rows() == ["3 demo", "1 helper"]
    machine("begin", "demo/demo")
    assert rows() == ["3 demo/other", "1 helper"]
    machine("begin", "demo")
    assert rows() == ["1 helper"]


def test_status_tells_what_is_recorded_about_a_plugin_or_skill_that_is_gone(machine):
    for target in ("demo", "demo:other"):
        machine("begin", target)
        machine("add", target, "bug", "go fails")
    (machine.demo / "skills/other/SKILL.md").unlink()
    assert "T1 found [bug] go fails" in machine("status", "demo:other")
    machine.install({"helper@market": machine.cache / "helper/2.0.0"})
    assert "now not installed" in machine("status")
    assert "T1 found [bug] go fails" in machine("status", "demo") and "T1 found" in machine("status", "demo@market")
    assert "not an installed plugin" in machine("status", "nothing", ok=False)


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
