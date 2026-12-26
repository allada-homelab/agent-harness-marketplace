"""End-to-end tests: drive bin/switchboard as hooks and the CLI do, against a temp state dir."""

import importlib.util
import json
from importlib.machinery import SourceFileLoader
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

BIN = Path(__file__).resolve().parent.parent / "bin" / "switchboard"
MODULE = BIN.parent.parent / "skills" / "switchboard" / "switchboard.py"

# A stand-in adapter: its resource lives in any directory holding a .demo-root file.
DEMO_ADAPTER = """
import os
RESOURCE = "demo-stack"
def applies(cwd): return os.path.exists(os.path.join(cwd, ".demo-root"))
def probe(): return {"running": False, "summary": "stopped", "served_from": [], "facts": {}}
def classify(command): return {"make up": "starts or stops", "make migrate": "migrates"}.get(command.strip())
def shared_writes(command): return ["demo-db"] if "psql demo -c 'UPDATE" in command else []
"""


# Inside a git command (a hook, `rebase --exec`) GIT_DIR and the like name the real repo, and every git that a test
# starts would write there, whatever its -C says.
NO_GIT_VARS = mock.patch.dict(os.environ)


def setUpModule():
    NO_GIT_VARS.start()
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        del os.environ[name]


def tearDownModule():
    NO_GIT_VARS.stop()


def dead_pid() -> int:
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


class Switchboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.cwd = self.home / "work"
        self.cwd.mkdir()
        (self.home / "state" / "adapters").mkdir(parents=True)
        (self.home / "state" / "adapters" / "demo.py").write_text(DEMO_ADAPTER)
        # Each session is its own live process, as each Claude Code session is.
        self.procs = {s: subprocess.Popen(["sleep", "600"]) for s in "ABC"}
        self.pids = {s: p.pid for s, p in self.procs.items()}

    def tearDown(self):
        for proc in self.procs.values():
            proc.kill()
            proc.wait()
        self.tmp.cleanup()

    def env(self, who, adapters="none", harness="claude", hook=False, inside=None):
        """The env a session's hooks (`hook`) or shell commands get on `harness`; `inside` names the
        Claude session it was launched from, whose variables it inherits."""
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("CLAUDE", "SWITCHBOARD", "PI_", "DSH_", "ANTIGRAVITY_"))
        }
        env.update(
            SWITCHBOARD_HOME=str(self.home / "state"),
            SWITCHBOARD_CLAUDE_SESSIONS=str(self.home / "no-registry"),
            SWITCHBOARD_ADAPTERS=adapters,
        )
        if inside:
            env.update(CLAUDE_CODE_SESSION_ID=f"sid-{inside}", CLAUDE_PID=str(self.pids[inside[0]]))
        if who and harness == "claude":
            env.update(CLAUDE_CODE_SESSION_ID=f"sid-{who}", CLAUDE_PID=str(self.pids[who[0]]))
        elif who and harness == "pi":  # the pi hook-runner adds PI_PID; pi's bash tool does not
            env.update(PI_SESSION_ID=f"sid-{who}", **({"PI_PID": str(self.pids[who[0]])} if hook else {}))
        elif who and harness == "agy":
            env.update(ANTIGRAVITY_CONVERSATION_ID=f"sid-{who}")
        elif who:
            env.update(DSH_SESSION_ID=f"sid-{who}")
        return env

    def cli(self, who, *args, ok=True, adapters="none", harness="claude", inside=None):
        out = subprocess.run([sys.executable, str(BIN), *args], capture_output=True, text=True,
                             env=self.env(who, adapters, harness, inside=inside), cwd=self.cwd)
        if ok is not None:
            self.assertEqual(out.returncode == 0, ok, f"{args}: rc={out.returncode}\n{out.stdout}{out.stderr}")
        return out

    def hook(self, who, event, adapters="none", harness="claude", inside=None, **payload):
        data = {"session_id": f"sid-{who}", "cwd": str(self.cwd), **payload}
        env = self.env(who, adapters, harness, hook=True, inside=inside)
        out = subprocess.run([sys.executable, str(BIN), "hook", event], input=json.dumps(data),
                             capture_output=True, text=True, env=env, cwd=self.cwd)
        self.assertEqual(out.returncode, 0, out.stderr)
        if not out.stdout.strip():
            return ""
        result = json.loads(out.stdout)
        if event == "stop":
            self.assertEqual(result["decision"], "block")
            return result["reason"]
        return result["hookSpecificOutput"]["additionalContext"]

    def db(self):
        return sqlite3.connect(self.home / "state" / "switchboard.db")

    def test_direct_messages_replies_and_stop_delivery(self):
        for s in "AB":
            self.hook(s, "session-start")
        b_name = self.cli("B", "whoami").stdout.split()[0]
        out = self.cli("A", "post", "can you rebase onto dev?", "--to", b_name).stdout
        pid = int(out.split("#")[1].split()[0])
        self.assertIn("sees this after its current tool call, or before it goes idle", out)
        self.cli("A", "post", "dev is green again")
        stopped = self.hook("B", "stop")  # the turn ends with a direct post unread: it continues
        self.assertIn(f"→ you #{pid}: can you rebase onto dev?", stopped)
        self.assertIn("dev is green again", stopped)
        self.assertIn("`switchboard reply <id> \"…\"`, without the #", stopped)  # the shell takes `#12` for a comment
        self.assertEqual(self.hook("B", "stop"), "", "a continued turn's stop does not block again")
        self.cli("A", "post", "broadcast only")
        self.assertEqual(self.hook("B", "stop"), "", "broadcasts wait for the next prompt")
        self.cli("B", "reply", str(pid), "rebased, pushed")
        self.assertEqual(self.hook("A", "stop", stop_hook_active=True), "", "a continued turn doesn't block on replies alone")
        self.assertIn(f"(re #{pid}): [reply] rebased, pushed", self.hook("A", "stop"))
        self.assertIn("--wait needs --to", self.cli("A", "post", "x", "--wait", "1", ok=False).stderr)
        waiting = subprocess.Popen([sys.executable, str(BIN), "post", "ready to merge?", "--to", b_name, "--wait", "1"],
                                   stdout=subprocess.PIPE, text=True, env=self.env("A"), cwd=self.cwd)
        deadline = time.time() + 20
        while time.time() < deadline:
            with self.db() as db:
                asked = db.execute("SELECT id FROM posts WHERE body = 'ready to merge?'").fetchone()
            if asked:
                break
            time.sleep(0.2)
        self.cli("B", "reply", str(asked[0]), "yes, merge")
        out, _ = waiting.communicate(timeout=30)
        self.assertEqual(waiting.returncode, 0, out)
        self.assertIn("yes, merge", out)
        self.cli("A", "lease", "box", "acquire")
        self.cli("B", "lease", "box", "kick", "--note", "user asked")
        self.assertIn(f"you no longer hold box: {b_name} kicked you. Stop using it", self.hook("A", "prompt", prompt="?"))

    def test_inbox_waits_for_a_post_to_this_session(self):
        for s in "AB":
            self.hook(s, "session-start")
        a_name = self.cli("A", "whoami").stdout.split()[0]
        self.assertEqual(self.cli("A", "inbox").stdout.strip(), "no new posts")
        timed_out = self.cli("A", "inbox", "--wait", "0", ok=False)
        self.assertEqual(timed_out.returncode, 3, timed_out.stdout + timed_out.stderr)
        waiting = subprocess.Popen([sys.executable, str(BIN), "inbox", "--wait", "1"],
                                   stdout=subprocess.PIPE, text=True, env=self.env("A"), cwd=self.cwd)
        self.cli("B", "post", "dev is green again")
        self.cli("B", "post", "I am taking AI-7", "--to", a_name)
        out, _ = waiting.communicate(timeout=30)
        self.assertEqual(waiting.returncode, 0, out)
        self.assertIn("I am taking AI-7", out)
        self.assertIn("dev is green again", out)
        self.assertEqual(self.cli("A", "inbox").stdout.strip(), "no new posts", "printed posts count as read")

    def test_registry_and_digest(self):
        self.hook("A", "session-start", source="startup")
        self.cli("A", "doing", "fixing", "AI-1")
        self.cli("A", "lease", "ticket:AI-1", "acquire", "--purpose", "factory: build")
        digest = self.hook("B", "session-start", source="startup")
        self.assertIn("1 other active session", digest)
        self.assertIn("fixing AI-1", digest)
        self.assertIn("holds ticket:AI-1", digest)
        who = self.cli("B", "who").stdout
        self.assertIn("work-sid-", who)
        self.assertIn("(you)", who)
        self.assertEqual((self.home / "state").stat().st_mode & 0o777, 0o700, "the state dir holds prompts")

    def test_digest_names_the_entry_point_when_the_cli_is_off_path(self):
        self.hook("A", "session-start")
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            digest = self.hook("B", "session-start")
        self.assertIn(f"run it as `python3 {BIN}`", digest)
        # Claude Code puts the plugin's bin on the agent's PATH, not on its hooks'.
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            env = {**self.env("B", hook=True), "CLAUDE_PLUGIN_ROOT": str(BIN.parent.parent)}
            out = subprocess.run([sys.executable, str(BIN), "hook", "session-start"], text=True, capture_output=True, env=env,
                                 input=json.dumps({"session_id": "sid-B", "cwd": str(self.cwd)}), cwd=self.cwd).stdout
        self.assertIn("you are", out)
        self.assertNotIn("PATH", out)

    def test_hook_rejects_an_unknown_event(self):
        out = self.cli("A", "hook", "bogus", ok=False)
        self.assertIn("usage: switchboard hook", out.stderr)

    def test_feed_delivery_once_and_directed(self):
        for s in "ABC":
            self.hook(s, "session-start")
        b_name = self.cli("B", "whoami").stdout.split()[0]
        self.cli("A", "post", "dev", "is", "broken", "--topic", "heads-up")
        self.cli("A", "send", "only for B", "--to", b_name)
        got = self.hook("B", "prompt", prompt="hi")
        self.assertIn("2 new post", got)
        self.assertIn("[heads-up] dev is broken", got)
        self.assertIn("only for B", got)
        self.assertEqual(self.hook("B", "post-tool", tool_name="Read", tool_input={}), "")
        c_got = self.hook("C", "post-tool", tool_name="Read", tool_input={})
        self.assertIn("dev is broken", c_got)
        self.assertNotIn("only for B", c_got)
        self.assertEqual(self.hook("A", "prompt", prompt="x"), "")

    def test_lease_queue_handoff(self):
        for s in "ABC":
            self.hook(s, "session-start")
        self.cli("A", "lease", "box", "join", "--est", "30", "--purpose", "e2e")
        self.assertIn("acquired box for 60m", self.cli("A", "lease", "box", "acquire").stdout)
        self.cli("B", "lease", "box", "join", "--est", "20", "--purpose", "evals")
        self.cli("C", "lease", "box", "join", "--est", "10", "--purpose", "smoke")
        self.assertIn("held by", self.cli("B", "lease", "box", "acquire", ok=False).stdout)
        status = self.cli("C", "lease", "box", "status").stdout
        self.assertIn("1. work-sid-", status)
        self.assertIn("(you)", status)
        self.cli("B", "lease", "box", "wait", "--timeout", "0", ok=False)
        self.cli("A", "lease", "box", "release", "--result", "pass: e2e green", "--state", "NOT checked")
        self.assertIn("first in the queue", self.cli("C", "lease", "box", "acquire", ok=False).stdout)
        nudge = self.hook("B", "prompt", prompt="?")
        self.assertIn("released box: pass: e2e green", nudge)
        self.assertIn("nobody has a current lease on box and you are first in the queue", nudge)
        self.assertIn("acquired box", self.cli("B", "lease", "box", "wait", "--timeout", "1").stdout)
        # --note and --summary are what agents reach for; both record the result.
        self.cli("B", "lease", "box", "release", "--note", "fail: evals red", "--state", "NOT checked")
        self.assertIn("acquired box", self.cli("C", "lease", "box", "acquire").stdout)
        self.cli("C", "lease", "box", "release", "--summary", "aborted: smoke skipped", "--state", "NOT checked")
        ledger = self.cli("C", "ledger", "ls", "--resource", "box").stdout
        self.assertIn("release: [box] pass: e2e green", ledger)
        self.assertIn("release: [box] fail: evals red", ledger)
        self.assertIn("release: [box] aborted: smoke skipped", ledger)

    def age(self, minutes, *columns):
        """Move stored times back, as if `minutes` had passed: "table.column" names."""
        with self.db() as db:
            for table, column in (name.split(".") for name in columns):
                db.execute(f"UPDATE {table} SET {column} = {column} - ?", (minutes * 60,))

    def test_a_turn_nobody_takes_passes_down_the_queue(self):
        for s in "ABC":
            self.hook(s, "session-start")
        def take(who, ok):
            return self.cli(who, "lease", "box", "acquire", ok=ok).stdout
        self.cli("A", "lease", "box", "join", "--est", "5", "--purpose", "first")
        self.age(30, "queue.joined_at")
        self.cli("B", "lease", "box", "join", "--est", "5", "--purpose", "second")
        self.assertIn("not queued", take("C", False))  # B joined just now and has its own 12 minutes
        self.assertIn("acquired box", take("B", True))  # A had its turn
        self.cli("B", "lease", "box", "release", "--result", "pass")
        self.assertIn("is first in the queue", take("C", False))  # A kept its place, and its turn starts again
        self.age(13, "ledger.ts")
        self.assertIn("acquired box", take("C", True))

    def test_a_dead_holder_does_not_delay_the_queue(self):
        for s in "ABC":
            self.hook(s, "session-start")
        self.cli("A", "lease", "box", "acquire", "--ttl", "8h")
        for s in "BC":
            self.cli(s, "lease", "box", "join", "--est", "5", "--purpose", "next")
        self.procs["A"].kill()
        self.procs["A"].wait()
        self.age(50, "queue.joined_at", "sessions.last_seen")
        self.assertIn("you are #2", self.cli("C", "lease", "box", "acquire", ok=False).stdout)  # B's 12 minutes start now
        self.age(13, "leases.expires")
        self.assertIn("took over from", self.cli("C", "lease", "box", "acquire").stdout)

    def test_a_lapsed_lease_stays_while_its_stack_is_in_use(self):
        probed = self.home / "probed.json"
        (self.home / "state" / "adapters" / "demo.py").write_text(
            DEMO_ADAPTER + f"def probe():\n    import json\n    return json.load(open({str(probed)!r}))\n")
        def stack(running, served=()):
            probed.write_text(json.dumps({"running": running, "summary": "state of /w", "served_from": served, "facts": {}}))
        def cli(who, *args, ok=True):
            return self.cli(who, "lease", "demo-stack", *args, ok=ok, adapters="demo").stdout
        def lapse(quiet):
            with self.db() as db:
                db.execute("UPDATE sessions SET last_seen = ?", (time.time() - quiet * 60,))
                db.execute("UPDATE leases SET expires = ?", (time.time() - 60,))
        for s in "AB":
            self.hook(s, "session-start")
        stack(True, ["/w"])
        cli("A", "acquire")
        for running, served in ((True, ["/w"]), (None, [])):  # in use, or a probe that can't tell
            stack(running, served)
            lapse(quiet=61)
            self.assertIn("stays theirs while", cli("B", "status"))
            self.assertIn("held by", cli("B", "acquire", ok=False))
            self.assertIn("held by", cli("B", "status"))
        cli("B", "join", "--est", "5", "--purpose", "next")
        stack(True, ["/w"])
        lapse(quiet=0)
        cli("A", "join", "--est", "90", "--purpose", "again")
        self.assertIn("acquired demo-stack for 240m: new", cli("A", "acquire", "--ttl", "4h", "--purpose", "new"),
                      "the holder comes before the queue while it uses the stack")
        with self.db() as db:
            self.assertEqual([name for name, in db.execute("SELECT session FROM queue")], ["sid-B"])
        stack(True)  # shared databases alone serve no checkout's code
        lapse(quiet=0)
        got = cli("B", "acquire")
        self.assertIn("whose lease had lapsed", got)
        self.assertIn("still running: state of /w", got)
        self.assertIn("I took demo-stack: your lease on it had lapsed", self.hook("A", "prompt", prompt="?"))
        stack(None)
        lapse(quiet=121)  # B was quiet for over 2h
        got = cli("A", "acquire")
        self.assertIn("whose lease had lapsed", got)
        self.assertIn("unknown whether it runs", got)

    def agent(self, who, agent_id, *args, ok=True, of=None):
        """Run a command as subagent `agent_id` of session `who`, as the pre-tool hook makes it run."""
        env = {**self.env(who, "demo"), "SWITCHBOARD_AGENT": f"sid-{of or who}:{agent_id}:team:tester"}
        out = subprocess.run([sys.executable, str(BIN), *args], capture_output=True, text=True, env=env, cwd=self.cwd)
        self.assertEqual(out.returncode == 0, ok, out.stdout + out.stderr)
        return out.stdout

    def sub_tool(self, who, command, **payload):
        data = {"session_id": f"sid-{who}", "cwd": str(self.cwd), "tool_name": "Bash", "tool_input": {"command": command, "timeout": 5}}
        out = subprocess.run([sys.executable, str(BIN), "hook", "pre-tool"], input=json.dumps(data | payload), capture_output=True,
                             text=True, env=self.env(who, "demo", hook=True), cwd=self.cwd)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout or "{}").get("hookSpecificOutput", {})

    def test_a_subagents_switchboard_command_carries_its_identity(self):
        self.hook("A", "session-start")
        sub = {"agent_id": "a1b2c3", "agent_type": "team:it's; x"}
        out = self.sub_tool("A", "switchboard whoami", **sub)
        self.assertNotIn("permissionDecision", out)
        self.assertEqual(out["updatedInput"]["timeout"], 5)
        got = subprocess.run(["sh", "-c", out["updatedInput"]["command"].replace("switchboard whoami", 'printf %s "$SWITCHBOARD_AGENT"')],
                             capture_output=True, text=True).stdout
        self.assertEqual(got, "sid-A:a1b2c3:team:it-s--x")
        # Auto mode can refuse a changed command once and get it back, changed.
        (self.cwd / ".demo-root").touch()
        both = self.sub_tool("A", "switchboard lease demo-stack acquire && make up", **sub)["updatedInput"]["command"]
        self.assertEqual(self.sub_tool("A", both, **sub)["updatedInput"]["command"], both)
        self.assertNotIn("updatedInput", self.sub_tool("A", "switchboard whoami"))
        self.assertNotIn("updatedInput", self.sub_tool("A", "ls", **sub))
        for command, calls in (
            ("python3 '/p/bin/switchboard' who", True),
            ("cd x && switchboard \\\n  lease box status", True),
            ('bash -c "switchboard doing x"', True),
            ("for v in who feed; do switchboard $v; done", True),
            ("S=/p/bin/switchboard; $S who", True),
            ('S="/usr/bin/python3 -B /p/bin/switchboard"\n$S lease box acquire', True),
            ('S="env X=1 /p/bin/switchboard"; $S lease box acquire', True),
            ("S=$(command -v switchboard); $S lease box acquire", True),
            ('"$(which switchboard)" lease box acquire', True),
            ('S="${S:-switchboard}"; $S who', True),
            ('f() { /p/bin/switchboard "$@"; }; f who', True),
            ("python3 -c 'import subprocess; subprocess.run([\"switchboard\", \"who\"])'", True),
            ("git diff modules/switchboard $W/docs", False),  # auto mode would refuse these for nothing
            ("O=/tmp/switchboard; ls $O", False),
            ("grep -rn switchboard docs | head", False),
            ("sed -n 1,9p skills/switchboard/switchboard.py", False),
            ('S=skills/switchboard/switchboard.py; grep -n "def who" $S', False),  # it does nothing when run
            ("python3 skills/switchboard/switchboard.py who", False),
            ("pr-flow -C /r start fix/switchboard", False),
        ):
            self.assertEqual("updatedInput" in self.sub_tool("A", command, **sub), calls, command)

    def test_a_subagent_has_its_own_status_under_its_session(self):
        for s in "AB":
            self.hook(s, "session-start")
        name = self.cli("A", "whoami").stdout.split()[0]
        self.cli("A", "doing", "the whole")
        self.agent("A", "a1b2c3", "doing", "one part")
        who = self.cli("B", "who").stdout
        self.assertIn("doing: the whole", who)
        self.assertRegex(who, r"\n    subagent tester-a1b2, .*: one part")
        self.assertEqual(who.count("  seen "), 2, "a subagent is no session of its own")
        self.assertEqual(self.agent("A", "a1b2c3", "whoami").split()[0], f"{name}/tester-a1b2")
        # A session started from a subagent's shell inherits the variable; it is not that subagent.
        self.assertNotIn("/", self.agent("B", "a1b2c3", "whoami", of="A").split()[0])
        self.hook("A", "session-start", source="compact")  # does not "replace" its own subagent
        self.assertIn("one part", self.cli("B", "who").stdout)

    def test_two_subagents_take_turns_and_the_session_can_step_in(self):
        (self.cwd / ".demo-root").touch()
        self.hook("A", "session-start")
        def may(command="make up", **payload):
            return "permissionDecision" not in self.sub_tool("A", command, **payload)
        one, two = {"agent_id": "a1"}, {"agent_id": "a2"}
        lease = ("lease", "demo-stack")
        self.agent("A", "a1", *lease, "acquire")
        self.assertEqual([may(**one), may(**two), may()], [True, False, False])
        self.agent("A", "a2", *lease, "acquire", ok=False)
        self.agent("A", "a2", *lease, "release", "--result", "x", "--state", "y", ok=False)
        self.assertIn("in the same session", self.cli("A", *lease, "acquire", adapters="demo").stdout)
        self.assertEqual([may(**one), may(**two), may()], [True, True, True], "the session's own lease covers its subagents")
        for act in (("acquire",), ("wait",)):
            self.assertIn("and that covers you", self.agent("A", "a2", *lease, *act))
        self.agent("A", "a2", *lease, "release", "--result", "x", "--state", "y", ok=False)
        self.assertEqual([may(**one), may(**two), may()], [True, True, True], "and stays the session's")
        self.cli("A", *lease, "release", "--result", "x", "--state", "y", adapters="demo")
        self.assertEqual([may(**one), may()], [False, False])
        self.agent("A", "a1", *lease, "acquire")
        self.cli("A", *lease, "wait", ok=False, adapters="demo")  # only `acquire` takes over
        self.cli("A", *lease, "join", "--est", "5", "--purpose", "next", adapters="demo")
        with self.assertRaises(subprocess.TimeoutExpired):  # it waits its turn
            subprocess.run([sys.executable, str(BIN), *lease, "wait"], env=self.env("A", "demo"), cwd=self.cwd, capture_output=True, timeout=2)
        self.assertTrue(may(**one))
        self.assertIn("session=sid-A ", self.cli("A", "show", "sid-").stdout, "an id prefix still names the session")

    def test_a_finished_subagent_hands_its_lease_to_its_session(self):
        self.hook("A", "session-start")
        def live():
            with self.db() as db:
                return [i for i, in db.execute("SELECT id FROM sessions WHERE parent IS NOT NULL AND ended_at IS NULL ORDER BY id")]
        for a in ("a1", "a2", "a3"):
            self.agent("A", a, "doing", a)
        self.agent("A", "a1", "lease", "box", "acquire")
        launch = {"status": "async_launched", "agentId": "a1"}
        self.assertEqual(self.hook("A", "post-tool", tool_name="Agent", tool_response=launch), "")
        self.hook("A", "prompt", prompt="<task-notification> <task-id>b9</task-id> <event>a1 a2</event> </task-notification>")
        self.hook("A", "prompt", prompt="<task-notification> <task-id>a1</task-id> <event>working</event> </task-notification>")
        self.assertEqual(live(), ["sid-A/a1", "sid-A/a2", "sid-A/a3"])
        got = self.hook("A", "prompt", prompt="<task-notification>\n<task-id>a1</task-id>\n<status>failed</status>\n</task-notification>")
        self.assertIn("I ended while I held box. The lease is yours now", got)
        self.hook("A", "post-tool", tool_name="Agent", tool_response={"status": "completed", "agentId": "a2", "content": "a3"})
        self.assertEqual(live(), ["sid-A/a3"])
        # A subagent's own subagent, and one that hands back its report while its session is busy.
        self.agent("A", "a4", "lease", "crate", "acquire")
        self.assertEqual(self.hook("A", "post-tool", agent_id="a3", tool_name="Agent", tool_response={"status": "completed", "agentId": "a4"}), "")
        self.assertIn("I ended while I held crate", self.hook("A", "post-tool", tool_name="Bash", tool_input={"command": "ls"}))
        self.hook("A", "post-tool", agent_id="a3", tool_name="SubagentHandback", tool_input={})
        self.assertEqual(live(), [])
        self.agent("A", "a3", "doing", "more")  # resumed
        self.assertEqual(live(), ["sid-A/a3"])
        self.hook("B", "session-start")
        self.cli("B", "lease", "box", "acquire", ok=False)
        self.cli("A", "lease", "box", "release", "--result", "x", "--state", "y")

    def test_waiting_subagents_still_go_one_at_a_time_when_the_holder_ends(self):
        self.hook("A", "session-start")
        self.agent("A", "a1", "lease", "box", "acquire")
        for a in ("a2", "a3"):
            self.agent("A", a, "lease", "box", "join", "--est", "5", "--purpose", a)
        self.hook("A", "post-tool", tool_name="Agent", tool_response={"status": "completed", "agentId": "a1"})
        self.assertNotIn("yours now", self.hook("A", "prompt", prompt="?"))
        self.agent("A", "a3", "lease", "box", "acquire", ok=False)
        self.assertIn("acquired box", self.agent("A", "a2", "lease", "box", "wait"))
        self.agent("A", "a3", "lease", "box", "acquire", ok=False)

    def test_the_session_hears_who_took_what_its_subagent_left_running(self):
        (self.home / "state" / "adapters" / "demo.py").write_text(DEMO_ADAPTER.replace('"running": False', '"running": True'))
        for s in "AB":
            self.hook(s, "session-start")
        self.agent("A", "a1", "lease", "demo-stack", "acquire")
        self.agent("A", "a1", "lease", "demo-stack", "release", "--result", "x", "--state", "left up")
        self.cli("A", "lease", "demo-stack", "acquire", adapters="demo")
        self.assertEqual(self.hook("A", "prompt", prompt="?"), "", "it needs no post from itself")
        with self.db() as db:
            db.execute("DELETE FROM leases")
        self.cli("B", "lease", "demo-stack", "acquire", adapters="demo")
        self.assertIn("which you left running", self.hook("A", "prompt", prompt="?"))

    def test_posts_reach_a_subagent_only_when_sent_to_it(self):
        for s in "AB":
            self.hook(s, "session-start")
        name = self.agent("A", "a1b2c3", "whoami").split()[0]
        self.agent("A", "a1b2c3", "post", "schema moved")
        self.assertIn("schema moved", self.hook("B", "prompt", prompt="?"))
        self.assertEqual(self.hook("A", "prompt", prompt="?"), "", "its session knows")
        self.cli("B", "post", "to all")
        self.cli("B", "post", "just you", "--to", name)
        got = self.hook("A", "post-tool", agent_id="a1b2c3", tool_name="Bash", tool_input={"command": "ls"})
        self.assertIn("just you", got)
        self.assertNotIn("to all", got)
        got = self.hook("A", "prompt", prompt="?")
        self.assertIn("to all", got)
        self.assertNotIn("just you", got)

    def test_a_session_hears_who_else_is_on_its_pr_ticket_or_worktree(self):
        main = self.repo("main", "dev")
        wt = self.home / "wt"
        subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "-b", "fix/x", str(wt)], check=True)
        pr = "https://github.com/o/r/pull/12"
        for s in "AB":
            self.assertNotIn("at work on", self.hook(s, "session-start", cwd=str(main)))
        self.hook("C", "session-start", cwd=str(wt))
        a_name, c_name = (self.cli(s, "whoami").stdout.split()[0] for s in "AC")
        self.hook("A", "prompt", cwd=str(main), prompt=f"AI-701 and AI-70, see {pr} and {pr}3")  # naming is not working on it
        self.assertEqual(self.hook("B", "prompt", cwd=str(main), prompt=f"look at AI-701 {pr}3"), "")
        self.cli("A", "doing", "AI-3217: 124 tests left")
        self.cli("A", "lease", "ticket:AI-321", "acquire")
        self.hook("A", "prompt", cwd=str(main), prompt="https://github.com/o/r/pull/124")
        for other in ("AI-32", "https://github.com/o/r/pull/124", "https://github.com/o/r/pull/321", "https://github.com/o/r/pull/3217"):
            self.assertEqual(self.hook("B", "prompt", cwd=str(main), prompt=other), "")
        self.cli("A", "doing", "AI-70: fixing #12")
        self.assertEqual(self.hook("B", "prompt", cwd=str(main), prompt="https://github.com/o/other/pull/12"), "")
        self.cli("C", "lease", "ticket:AI-99", "acquire")
        got = self.hook("B", "prompt", cwd=str(main), prompt=f"take AI-70, AI-99 and {pr}")
        lines = [line for line in got.splitlines() if "at work on" in line]
        self.assertEqual(len(lines), 2)
        self.assertIn(f"{a_name} is at work on AI-70, {pr} too (doing: AI-70: fixing #12", next(x for x in lines if a_name + " is" in x))
        self.assertIn(f"{c_name} is at work on AI-99 too", got)
        self.assertEqual(self.hook("B", "prompt", cwd=str(main), prompt="see AI-7012 https://github.com/o/r/pull/1"), "")
        self.cli("C", "name", "factory AI-98")
        self.cli("C", "doing", "AI-98")
        hint = self.hook("B", "prompt", cwd=str(main), prompt="AI-98").split("`")[1]
        self.assertIn("to factory AI-98", self.cli("B", *shlex.split(hint)[1:]).stdout, "the command works as it is printed")
        self.cli("C", "name", c_name)
        edit = {"cwd": str(main), "tool_name": "Edit", "tool_input": {"file_path": str(wt / "x.py")}}
        back = {**edit, "tool_input": {"file_path": str(main / "x.py")}}
        self.assertNotIn("at work on", self.hook("B", "prompt", cwd=str(main), prompt=f"go on with AI-70 and {pr}"))  # once
        with self.db() as db:  # it has been there since this morning
            db.execute("UPDATE activity SET ts = ts - 8 * 3600 WHERE session = 'sid-C'")
        self.assertIn(f"{c_name} is at work on the worktree wt too", self.hook("B", "post-tool", **edit))
        self.assertEqual([self.hook("B", "post-tool", **e) for e in (back, edit)], ["", ""])  # back there is no news
        self.procs["D"] = subprocess.Popen(["sleep", "600"])
        self.pids["D"] = self.procs["D"].pid
        self.assertIn(f"{c_name} is at work on the worktree wt too", self.hook("D", "session-start", cwd=str(wt)))
        with self.db() as db:
            db.execute("UPDATE sessions SET last_seen = last_seen - 7 * 3600")
        self.assertNotIn("at work on", self.hook("C", "prompt", cwd=str(main), prompt="AI-70"))

    def test_a_kick_gives_the_turn_to_whoever_was_told_to_take_it(self):
        for s in "ABC":
            self.hook(s, "session-start")
        lease = ("lease", "box")
        self.cli("A", *lease, "acquire")
        self.cli("B", *lease, "join", "--est", "20", "--purpose", "waits")
        self.assertIn("it is your turn", self.cli("C", *lease, "kick", "--note", "the user said: take it").stdout)
        with self.db() as db:
            self.assertEqual([s for s, in db.execute("SELECT session FROM queue ORDER BY id")], ["sid-C", "sid-B"], "older versions read it so")
        self.assertNotIn("you are first", self.hook("B", "prompt", prompt="?"))
        with self.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM posts WHERE body LIKE '%you are first%'").fetchone()[0], 0)
        self.cli("B", *lease, "acquire", ok=False)
        self.cli("C", *lease, "acquire")
        self.cli("C", *lease, "release", "--result", "x")
        self.assertIn("you are first in the queue", self.hook("B", "prompt", prompt="?"))
        self.cli("C", *lease, "kick", "--note", "again")  # free, but B is ahead
        self.cli("C", *lease, "acquire")
        self.cli("C", *lease, "release", "--result", "x")
        self.cli("B", *lease, "leave")
        self.cli("C", *lease, "kick", "--note", "nobody", ok=False)

    def test_the_user_holds_a_lease_that_a_session_took_for_them(self):
        probed = self.home / "probed.json"
        (self.home / "state" / "adapters" / "demo.py").write_text(
            DEMO_ADAPTER.replace(".get(command.strip())", '.get("make up" if "make up" in command else "")') + f"def probe():\n    import json\n    return json.load(open({str(probed)!r}))\n")
        probed.write_text(json.dumps({"running": True, "summary": "runs from /w", "served_from": ["/w"], "facts": {}}))
        (self.cwd / ".demo-root").touch()
        for s in "ABC":
            self.hook(s, "session-start", adapters="demo")
        def stack(who, *args, ok=True):
            out = self.cli(who, "stack", *args, ok=ok, adapters="demo")
            return out.stdout + out.stderr
        def left():
            with self.db() as db:
                holder, name, expires, purpose = db.execute("SELECT holder, holder_name, expires, purpose FROM leases").fetchone()
            return holder.partition(":")[0], name, round((expires - time.time()) / 60), purpose
        def queue():
            with self.db() as db:
                return [s for s, in db.execute("SELECT session FROM queue ORDER BY id")]
        def gate(who, command="make up"):
            return self.sub_tool(who, command).get("permissionDecisionReason", "")
        users = ("human", "the user", 120, "tries PR 5 at :3000")
        for_user = ("acquire", "--for-user", "--purpose", "tries PR 5 at :3000")

        stack("A", "acquire", "--ttl", "4h", "--purpose", "prove PR 5")
        self.cli("A", "ledger", "add", "seeded 2 rows", "--resource", "db", "--rollback", "delete them")
        self.assertIn("held by", stack("B", *for_user, ok=False))
        self.assertEqual(left()[0], "sid-A", "another session's lease is not theirs to give")
        self.assertIn("it gives it to the user itself", self.agent("A", "a1", "stack", *for_user, ok=False))
        stack("B", "join", "--est", "30", "--purpose", "waits")
        stack("A", "join", "--est", "30", "--purpose", "after them")
        for command, why in (("switchboard stack acquire --for-user --purpose 'a; b' && make up", "after it gives the lease"),
                             ('switchboard stack acquire --purpose x 2>&1 \\\n "--for-user"; make up', "after it gives the lease"),
                             ("make up && switchboard stack acquire --for-user", ""),
                             ('A=1 /p/bin/switchboard lease "demo-stack" acquire --for && make up', "after it gives the lease"),
                             ('git commit -m "doc: switchboard stack acquire --for-user" && make up', ""),
                             ("switchboard stack acquire --purpose 'not --for-user' && make up", "")):
            self.assertIn(why, gate("A", command)) if why else self.assertEqual(gate("A", command), "", command)
        out = stack("A", *for_user)
        self.assertIn("acquired demo-stack for 120m for the user: tries PR 5", out)
        self.assertIn("not marked as undone: #", out, "the session hears what it leaves, as at a release")
        self.assertEqual((left(), queue()), (users, ["sid-B", "sid-A"]), "ahead of the queue, and A keeps its later turn")
        stack("A", "leave")

        for who in "AB":  # also the session that gave it to them
            self.assertIn("the user is using it", gate(who))
            self.assertIn("Ask the user before you change it", gate(who))
            self.assertIn("ask them if you need it", stack(who, "acquire", ok=False))
            self.assertIn("the user does. Only when they say", stack(who, "release", "--result", "x", "--state", "x", ok=False))
            stack(who, "renew", "--ttl", "9h", ok=False)
            self.hook(who, "post-tool", adapters="demo", tool_name="Bash", tool_input={"command": "ls"})
            self.hook(who, "prompt", adapters="demo", prompt="go on")
        self.assertEqual(left(), users, "no session extends it")
        self.assertIn("demo-stack: held by the user since", self.hook("C", "session-start", adapters="demo"))
        self.assertNotIn("-terminal", self.cli("B", "who", "--all", adapters="demo").stdout, "a lease alone lists no session")
        with self.db() as db:  # versions before 0.18.0 honour a lease only while its holder's session is live
            self.assertEqual(db.execute("SELECT ended_at, pid FROM sessions WHERE id LIKE 'human:%'").fetchall(), [(None, None)])
        self.assertIn("already the user's", stack("C", "acquire", "--for-user", "--ttl", "3h"))
        stack("C", "acquire", "--for-user", "--ttl", "5m")
        self.assertEqual(left(), ("human", "the user", 180, "tries PR 5 at :3000"))

        out = stack("C", "release", "--for-user", "--result", "'done, thanks'", "--state", "runs from /w")
        self.assertIn("released demo-stack; next: ", out)
        self.assertIn("the user is done: 'done, thanks'", self.cli("A", "feed", adapters="demo").stdout)
        self.assertIn("you are first in the queue", self.hook("B", "prompt", adapters="demo", prompt="?"))
        self.assertIn("the user doesn't hold", stack("C", "release", "--for-user", "--result", "x", "--state", "x", ok=False))
        self.assertIn("is first in the queue", stack("C", *for_user, ok=False), "a free resource goes by the queue")
        stack("B", "acquire", "--for-user")
        self.assertEqual((left(), queue()), (("human", "the user", 120, None), []), "B's turn, not B's plan")
        stack("B", "join", "--est", "30", "--purpose", "waits")
        self.cli("A", "lease", "box", "acquire")
        self.cli("A", "lease", "box", "join", "--est", "5", "--purpose", "an older place, on another resource")
        with self.db() as db:
            db.execute("UPDATE queue SET id = (SELECT min(id) - 1 FROM queue) WHERE resource = 'box'")
        stack("C", "kick", "--note", "the user said: I use it now")
        self.cli("A", "lease", "box", "release", "--result", "x")
        self.cli("A", "lease", "box", "leave")
        stack("C", *for_user)
        # They agree to a change while B waits: the lease goes to C and back to them, and never to B.
        stack("C", "kick", "--note", "the user said: yes, restart it")
        stack("B", "acquire", ok=False)
        stack("C", "acquire", "--purpose", "restart it for them")
        stack("C", *for_user)
        self.assertEqual((left(), queue()), (users, ["sid-B"]))
        self.assertIn("it is your turn", stack("C", "kick", "--note", "the user said: take it"))
        self.assertIn("kicked the user, next in turn", self.cli("C", "feed", adapters="demo").stdout)
        stack("C", "acquire", "--purpose", "C's own")
        self.assertEqual(left()[0], "sid-C")

    def test_the_users_lease_ends_by_itself_and_the_next_holder_tells_them(self):
        probed = self.home / "probed.json"
        (self.home / "state" / "adapters" / "demo.py").write_text(
            DEMO_ADAPTER + f"def probe():\n    import json\n    return json.load(open({str(probed)!r}))\n")
        probed.write_text(json.dumps({"running": True, "summary": "runs from /w", "served_from": ["/w"], "facts": {}}))
        def stack(who, *args, ok=True):
            return self.cli(who, "lease", "demo-stack", *args, ok=ok, adapters="demo").stdout
        for s in "AB":
            self.hook(s, "session-start")
        stack("A", "acquire", "--for-user", "--ttl", "20m", "--purpose", "a short look")
        stack("B", "join", "--est", "30", "--purpose", "waits")
        with self.db() as db:
            db.execute("UPDATE sessions SET last_seen = last_seen - 13 * 3600 WHERE id LIKE 'human:%'")
        self.assertIn("held by the user", stack("B", "status"), "it lasts as long as was asked, however quiet they are")
        with self.db() as db:
            db.execute("UPDATE sessions SET last_seen = ?", (time.time(),))
            self.assertAlmostEqual(db.execute("SELECT expires FROM leases").fetchone()[0] - time.time(), 20 * 60, delta=30)
            db.execute("UPDATE leases SET expires = ?", (time.time() - 5,))  # the stack still runs, and they were here just now
        self.assertIn("free (last lease, the user's, lapsed)", stack("B", "status"))
        self.assertIn("is first in the queue", stack("A", "acquire", "--for-user", ok=False), "more time was not asked for in time")
        out = stack("B", "wait", "--timeout", "1")
        self.assertIn("took over from the user, whose lease had lapsed", out)
        self.assertIn("you must tell them in your reply that you took it", out)
        self.hook("B", "post-tool", tool_name="Bash", tool_input={"command": "ls"})
        self.assertNotIn("must tell them", stack("B", "acquire"), "said once")

    def test_a_person_in_a_terminal_holds_a_lease_as_the_user(self):
        self.hook("A", "session-start")
        self.cli("A", "lease", "other", "acquire", "--for-user")
        env = self.env(None)
        def terminal(*args):
            return subprocess.run([sys.executable, str(BIN), *args], capture_output=True, text=True, env=env, cwd=self.cwd).stdout
        self.assertIn("for 120m", terminal("lease", "box", "acquire"))  # they took it in a terminal themselves
        self.assertIn("held by the user until", self.cli("A", "lease", "box", "acquire", ok=False).stdout)
        self.assertIn("-terminal", self.cli("A", "who").stdout, "a terminal is listed")
        self.assertIn("box: held by the user since", self.cli("A", "who").stdout, "no adapter reports it")
        self.assertIn("box: held by the user since", self.hook("B", "session-start"))
        terminal("lease", "box", "renew")
        with self.db() as db:
            self.assertAlmostEqual(db.execute("SELECT expires FROM leases WHERE resource = 'box'").fetchone()[0] - time.time(), 7200, delta=30)
        self.assertIn("released box", terminal("lease", "box", "release", "--result", "done"))
        self.cli("A", "lease", "box", "acquire")
        terminal("lease", "box", "join", "--est", "3h", "--purpose", "mine next")
        self.cli("B", "lease", "box", "join", "--est", "30", "--purpose", "b")
        self.cli("A", "lease", "box", "join", "--est", "30", "--purpose", "a, last")
        self.cli("A", "lease", "box", "release", "--result", "x")
        self.assertIn("for 180m for the user: mine next", self.cli("A", "lease", "box", "acquire", "--for-user").stdout, "their own turn")
        with self.db() as db:
            self.assertEqual([s for s, in db.execute("SELECT session FROM queue ORDER BY id")], ["sid-B", "sid-A"], "A keeps its own")
        self.assertIn("next: ", self.cli("A", "lease", "box", "release", "--for-user", "--result", "done").stdout)
        self.cli("B", "lease", "box", "acquire")
        with self.db() as db:
            db.execute("UPDATE sessions SET last_seen = last_seen - 13 * 3600 WHERE id LIKE 'human:%'")
        self.cli("A", "who")
        self.cli("A", "lease", "box", "acquire", "--for-user", ok=False)
        self.assertNotIn("-terminal", self.cli("A", "who").stdout, "a closed terminal does not come back")

    def test_a_change_stays_listed_until_it_is_undone(self):
        for s in "AB":
            self.hook(s, "session-start")
        def stack(who, *args):
            return self.cli(who, "lease", "demo-stack", *args, adapters="demo").stdout
        stack("A", "acquire")
        self.assertIn("`switchboard ledger undone 2`", self.cli("A", "ledger", "add", "2 rows", "--resource", "db", "--rollback", "delete them").stdout)
        self.cli("A", "ledger", "add", "stamped 0042", "--resource", "db")
        self.cli("A", "ledger", "add", "read only", "--resource", "db", "--rollback", "None needed")
        self.cli("A", "ledger", "add", "dropped t", "--resource", "db", "--rollback", "none possible: rows are gone")
        out = stack("A", "release", "--result", "pass", "--state", "stopped")
        self.assertIn("not marked as undone: #2", out)
        self.assertIn("| undo: delete them", out)
        self.assertNotIn("read only", out)
        self.assertIn("not marked as undone: #2", self.cli("B", "show", "sid-A").stdout)
        self.cli("B", "ledger", "undone", "#2")
        self.assertIn("(undone ", self.cli("B", "ledger", "ls").stdout)
        for got in (self.cli("B", "ledger", "ls", "--open").stdout, stack("B", "acquire"), self.cli("B", "show", "sid-A").stdout):
            self.assertIn("stamped 0042 | undo: not recorded", got)
            self.assertNotIn("| undo: delete them", got)
            self.assertIn("dropped t | undo: none possible", got)
        for i in range(5):
            self.cli("A", "ledger", "add", f"more {i}", "--resource", "db")
        stack("B", "release", "--result", "x", "--state", "y")
        got = stack("B", "acquire")
        self.assertNotIn("dropped t", got)
        self.assertIn("- more: `switchboard ledger ls --open`", got)
        with self.db() as db:  # what an older version left
            db.executescript("ALTER TABLE ledger DROP COLUMN undone_at; PRAGMA user_version = 8; UPDATE ledger SET ts = ts - 90000 WHERE id < 6")
        got = self.cli("B", "ledger", "ls", "--open").stdout
        self.assertNotIn("stamped 0042", got)
        self.assertIn("more 4", got)
        self.cli("B", "ledger", "undone", "1", ok=False)  # an acquire is no change

    def test_status_names_the_branch_a_resource_serves(self):
        repo = self.repo("app", "feat/bga")
        (self.home / "state" / "adapters" / "demo.py").write_text(DEMO_ADAPTER.replace(
            '"running": False, "summary": "stopped", "served_from": []', f'"running": True, "summary": "up", "served_from": [{str(repo)!r}]'))
        self.hook("A", "session-start")
        self.assertIn("observed: up (app is on feat/bga)", self.cli("A", "lease", "demo-stack", "status", adapters="demo").stdout)

    def test_show_names_what_is_needed_to_pick_up_the_work(self):
        main = self.repo("main", "dev")
        wt = self.home / "wt"
        subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "-b", "fix/x", str(wt)], check=True)
        self.hook("A", "session-start", cwd=str(main))
        self.hook("A", "post-tool", cwd=str(main), tool_name="Write", tool_input={"file_path": str(wt / "x.py")})
        self.hook("A", "post-tool", cwd=str(wt), tool_name="Bash", tool_input={"command": "gh pr create --fill"},
                  tool_response={"stdout": "https://github.com/o/r/pull/5"})
        self.hook("A", "prompt", cwd=str(main), prompt="thanks")
        got = self.cli("B", "show", "sid-A").stdout.partition("history:")[0]
        self.assertIn(f"worktree: {os.path.realpath(wt)} (fix/x)", got)
        self.assertIn("opened https://github.com/o/r/pull/5", got)
        main.rename(self.home / "moved")  # git answers nothing in the worktree now, as when it takes too long
        self.assertIn(f"worktree: {os.path.realpath(wt)} (branch unknown)", self.cli("B", "show", "sid-A").stdout)

    def test_who_keeps_the_worktree_of_a_session_that_sits_in_the_main_checkout(self):
        main = self.repo("main", "dev")
        wt = self.home / "wt"
        subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "-b", "fix/x", str(wt)], check=True)
        def place():
            return next(x for x in self.cli("B", "who").stdout.splitlines() if "  seen " in x and "(you)" not in x).split()[1]
        self.hook("A", "session-start", cwd=str(main))
        self.assertEqual(place(), "main@dev")
        self.hook("A", "post-tool", cwd=str(main), tool_name="Write", tool_input={"file_path": str(wt / "x.py")})
        self.hook("A", "prompt", cwd=str(main), prompt="go on")
        self.assertEqual(place(), "wt@fix/x")
        self.hook("A", "session-start", cwd=str(main), source="compact")
        self.assertEqual(place(), "wt@fix/x")
        subprocess.run(["git", "-C", str(main), "worktree", "remove", str(wt)], check=True)
        self.hook("A", "prompt", cwd=str(main), prompt="go on")
        self.assertEqual(place(), "main@dev", "its worktree is gone")
        subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", str(wt), "fix/x"], check=True)
        subprocess.run(["git", "-C", str(main), "checkout", "-q", "-b", "other"], check=True)  # in a terminal
        self.hook("A", "prompt", cwd=str(main), prompt="go on")
        self.assertEqual(place(), "main@other")
        self.hook("C", "session-start", cwd=str(wt))  # sits in it, and then edits elsewhere
        self.hook("C", "post-tool", cwd=str(wt), tool_name="Write", tool_input={"file_path": str(self.repo("docs", "dev") / "x.md")})
        with self.db() as db:
            db.execute("UPDATE activity SET ts = ts - 8 * 3600")
        self.assertIn("is at work on the worktree wt too", self.hook("B", "prompt", cwd=str(wt), prompt="?"))

    def test_a_session_first_seen_in_a_tool_call_is_placed_at_its_next_prompt(self):
        main, wt = self.repo("main", "dev"), self.home / "wt"
        subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "-b", "fix/x", str(wt)], check=True)
        for s in "AB":  # the state file is new, or was deleted, while they ran
            self.hook(s, "pre-tool", cwd=str(wt), tool_name="Bash", tool_input={"command": "ls"})
        self.assertIn("is at work on the worktree wt too", self.hook("B", "prompt", cwd=str(wt), prompt="?"))
        self.assertNotIn("at work on", self.hook("B", "prompt", cwd=str(wt), prompt="?"), "once")
        self.assertIn("wt@fix/x", self.cli("A", "show", "sid-B").stdout)

    def test_a_terminal_used_in_a_worktree_is_not_at_work_there(self):
        main, wt = self.repo("main", "dev"), self.home / "wt"
        subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "-b", "fix/x", str(wt)], check=True)
        self.cwd = wt
        self.assertIn("-terminal", self.cli(None, "whoami").stdout)
        self.assertNotIn("at work on", self.hook("A", "session-start"))
        self.assertIn("is at work on the worktree wt too", self.hook("B", "session-start"), "a session is")

    def test_a_first_user_is_told_how_to_guard_a_stack(self):
        out = self.cli("A", "stack", "status", ok=False).stderr
        example = re.search(r"Copy (\S+) into (\S+)/ \(create it\) and", out)
        self.assertTrue(Path(example[1]).is_file())
        self.assertEqual(example[2], str(self.home / "state" / "adapters"))
        self.hook("B", "session-start")
        self.assertNotIn("stack status", self.hook("A", "session-start"))

    def test_an_abandoned_stack_is_one_with_no_live_session_behind_it(self):
        wt = self.home / "wt"
        wt.mkdir()
        (self.home / "state" / "adapters" / "demo.py").write_text(DEMO_ADAPTER.replace(
            '"running": False, "summary": "stopped", "served_from": []', f'"running": True, "summary": "up", "served_from": [{str(wt)!r}]'))
        def status(who="B"):
            return self.cli(who, "lease", "demo-stack", "status", adapters="demo").stdout
        for s in "ABC":
            self.hook(s, "session-start")
        self.assertIn("MISMATCH", status(), "somebody started it by hand")
        self.cli("A", "lease", "demo-stack", "acquire", adapters="demo")
        out = self.cli("A", "lease", "demo-stack", "release", "--result", "pass", "--state", "left up, docker ps", adapters="demo").stdout
        self.assertIn("still running: up", out)
        self.assertNotIn("--state", out)
        self.assertNotIn("ABANDONED", status(), "its last holder is live")
        with self.db() as db:
            db.execute("UPDATE sessions SET ended_at = 1 WHERE id = 'sid-A'")
        self.assertIn("MISMATCH", status(), "C may run an older version, which notes no visits")
        self.pre_tool("C", f"cat a\0/b {self.home}/{'x' * 300}/y", self.cwd)
        self.assertIn("ABANDONED", status(), "C notes its visits, and none was there")
        self.pre_tool("C", f"cd {wt} && pytest", self.cwd)
        self.assertIn("MISMATCH", status(), "C works in a served directory outside git")
        with self.db() as db:
            db.execute("DELETE FROM activity WHERE session = 'sid-C' AND value LIKE '%wt'")
        def but(sql, *params, who="B"):
            """The status with one change to the database, which is then undone."""
            with self.db() as db, sqlite3.connect(self.home / "saved") as saved:
                db.backup(saved)
                db.execute(sql, params)
            got = status(who)
            with self.db() as db, sqlite3.connect(self.home / "saved") as saved:
                saved.backup(db)
            return got
        seen = "UPDATE ledger SET observed = ? WHERE kind = 'release'"
        self.assertIn("MISMATCH", but(seen, json.dumps({"running": False, "served_from": []})), "it was down when the lease ended")
        self.assertIn("MISMATCH", but(seen, json.dumps({"running": True, "served_from": ["/other"]})))
        self.assertIn("MISMATCH", but("INSERT INTO leases (resource, holder, holder_name, since, expires)"
                                      " VALUES ('demo-stack', 'human:u', 'the user', 1, 2)"), "the user had it last, and may still use it")
        self.assertIn("MISMATCH", but("UPDATE sessions SET pid = (SELECT pid FROM sessions WHERE id = 'sid-A') WHERE id = 'sid-C'"),
                      "the holder's process lives on after /clear")
        # A kicked holder that is live: the kick is another, ended session's entry.
        with self.db() as db:
            db.execute("UPDATE ledger SET kind = 'kick', session = 'sid-C' WHERE kind = 'release'")
        self.assertIn("MISMATCH", but("UPDATE sessions SET ended_at = CASE id WHEN 'sid-C' THEN 1 END"))
        self.assertIn("ABANDONED", status())
        self.assertIn("MISMATCH", but("UPDATE sessions SET pid = NULL WHERE id = 'sid-A'"), "nothing shows a terminal is gone")
        lapsed = "DELETE FROM ledger WHERE kind != 'acquire'"
        self.assertIn("MISMATCH", but(lapsed), "the last holder never worked there")
        (wt / ".git").mkdir(parents=True)
        with self.db() as db:
            db.execute("INSERT INTO activity (session, ts, kind, value) VALUES ('sid-A', 1, 'worktree', ?)", (str(wt),))
        self.assertIn("ABANDONED", but(lapsed), "it died holding the lease")
        self.pre_tool("B", f"git -C {wt} log", self.cwd)
        self.assertIn("ABANDONED", status(), "B, who asks, only looked")
        self.assertIn("MISMATCH", but("UPDATE sessions SET cwd = ? WHERE id = 'sid-B'", str(wt)), "B sits there itself")
        # C runs something on it without entering it, in a turn that began elsewhere.
        (wt / "app").mkdir()
        (self.home / "link").symlink_to(wt)
        near = str(self.home / "near")
        for command, cwd in ((f"W={self.home}/link/app; cd $W && pytest e2e", self.cwd), ("make -C ../wt test", near),
                             ("uv --directory=../wt run pytest", near), ("make -C wt test", str(self.home)),
                             ("cd $SWITCHBOARD_HOME/../wt && pytest", self.cwd),
                             (f"cd {self.home} && uv run pytest wt/tests", self.cwd),
                             (f"cd {self.home.parent} && cd {self.home.name} && make -C wt test", self.cwd), (f"uv run pytest '{wt}/tests'", self.cwd)):
            with self.db() as db:
                db.execute("DELETE FROM activity WHERE session = 'sid-C' AND value LIKE '%wt'")
            self.assertIn("ABANDONED", status())
            self.assertEqual(self.pre_tool("C", command, cwd), "allow")
            self.assertIn("MISMATCH", status(), command)
        self.assertIn("MISMATCH: demo-stack is running but nobody has a current lease; sessions working there: ", status())
        self.assertNotIn("visited", self.cli("B", "show", "sid-C").stdout)

    def test_a_broken_adapter_is_said_to_the_agent(self):
        (self.home / "state" / "adapters" / "demo.py").write_text("raise RuntimeError('boom')")
        warning = "demo.py failed to load (RuntimeError: boom). Commands on its resource run WITHOUT a lease check"
        self.assertIn(warning, self.hook("A", "session-start", adapters="demo"))
        (self.home / "state" / "adapters" / "other.py").write_text("raise RuntimeError('bang')")
        got = self.hook("A", "prompt", adapters="demo,other", prompt="hi").splitlines()
        self.assertEqual([warning in got[0], "other.py failed to load (RuntimeError: bang)" in got[1]], [True, True])

    def test_what_the_harness_submits_is_not_the_users_ask(self):
        self.hook("A", "session-start")
        self.hook("A", "prompt", prompt="fix AI-3217 " + "x" * 400)
        for text in ("<task-notification> <task-id>b1</task-id> AI-4001", '<agent-message from="a1">done</agent-message>',
                     "<cross-session-message from='x'>hi</cross-session-message>", "[Cross-session idle notice] web-1"):
            self.hook("A", "prompt", prompt=text)
        with self.db() as db:
            prompts = [v for v, in db.execute("SELECT value FROM activity WHERE kind = 'prompt'")]
            tickets = [v for v, in db.execute("SELECT value FROM activity WHERE kind = 'ticket' ORDER BY id")]
        self.assertEqual(prompts, ["fix AI-3217 " + "x" * 400])
        self.assertEqual(tickets, ["AI-3217", "AI-4001"])

    def test_the_author_of_an_unseen_post_is_told_once(self):
        for s in "ABC":
            self.hook(s, "session-start")
        for s in "BC":
            self.cli("A", "post", "please look", "--to", self.cli(s, "whoami").stdout.split()[0])
        self.assertEqual(self.hook("A", "prompt", prompt="?"), "")  # too soon to say
        self.hook("B", "prompt", prompt="?")  # B sees its post
        self.age(16, "posts.ts")
        self.procs["C"].kill()
        self.procs["C"].wait()
        told = self.hook("A", "prompt", prompt="?")
        self.assertIn("has not seen your post #2 from 16m ago: that session has ended", told)
        self.assertNotIn("#1", told)
        self.assertEqual(self.hook("A", "prompt", prompt="?"), "")

    def test_acquiring_a_lease_you_hold_extends_it(self):
        self.hook("A", "session-start")
        self.cli("A", "lease", "box", "acquire", "--purpose", "one")
        def left():
            with self.db() as db:
                expires, purpose = db.execute("SELECT expires, purpose FROM leases").fetchone()
            return round((expires - time.time()) / 60), purpose
        self.assertIn("already yours until", self.cli("A", "lease", "box", "acquire", "--ttl", "4h", "--purpose", "two").stdout)
        self.assertEqual(left(), (240, "two"))
        self.cli("A", "lease", "box", "acquire", "--ttl", "5m")
        self.assertEqual(left(), (240, "two"))
        self.cli("A", "lease", "box", "renew")
        self.assertEqual(left(), (240, "two"), "a renew without a length is no 60 minutes from now")
        self.cli("A", "lease", "box", "renew", "--ttl", "30m")
        self.assertEqual(left(), (30, "two"))
        self.cli("A", "lease", "box", "renew")
        self.assertEqual(left(), (60, "two"))

    def test_the_example_adapter_works(self):
        (self.home / "state" / "adapters" / "demo.py").write_text((MODULE.parent / "references" / "example-adapter.py").read_text())
        (self.cwd / "docker-compose.yml").touch()
        self.hook("A", "session-start", adapters="demo")
        self.assertIn("dev-stack", self.cli("A", "who", adapters="demo").stdout)
        for command, denied in (("cd x && docker compose up -d", True), ("set -e\n make restart", True), ("alembic upgrade head", True),
                                ("A=1 docker compose -f x.yml rm -sf", True), ("docker compose exec api alembic upgrade head", True),
                                ("uv run alembic stamp head", True), ("docker compose logs web", False), ("make test", False),
                                ("docker compose \\\n -f 'a.yml' \\\n up -d", True), ("docker compose exec web rm -rf x", False),
                                ("docker compose run --rm web npm start", False),
                                ("# Stop the app's stack\ndocker compose down\n# it's down", True), ("bash -lc 'cd x; make up'", True),
                                ('bash -c "cd x && docker compose up -d"', True), ('echo "say \\"hi" && make up && echo "x"', True),
                                ("echo don\\'t && make up && echo it\\'s", True), ('echo "a # b" && make up', True),
                                ("cat > n.md <<'EOF' && make up\nit's up\nEOF\ncurl -s 'x'", True), ("cat > n.md <<EOF\nmake up\nEOF", False),
                                ("cat > n.md <<'EOF'\nit's up\nEOF\nmake up\ncurl -s 'x'", True), ("git commit -m 'fix\n\nmake up'", False)):
            data = {"session_id": "sid-A", "cwd": str(self.cwd), "tool_name": "Bash", "tool_input": {"command": command}}
            out = subprocess.run([sys.executable, str(BIN), "hook", "pre-tool"], input=json.dumps(data), capture_output=True,
                                 text=True, env=self.env("A", "demo", hook=True), cwd=self.cwd).stdout
            self.assertEqual("deny" in out, denied, command)

    def test_release_requires_a_shared_state_statement(self):
        self.hook("A", "session-start")
        self.cli("A", "lease", "demo-stack", "acquire", adapters="demo")
        self.assertIn("--state", self.cli("A", "lease", "demo-stack", "release", "--result", "pass", ok=False,
                                          adapters="demo").stderr)
        self.cli("A", "lease", "ticket:AI-77", "acquire")  # a claim on a ticket leaves nothing running
        self.cli("A", "lease", "ticket:AI-77", "release", "--result", "merged")
        self.assertIn("release: [ticket:AI-77] merged\n", self.cli("A", "ledger", "ls").stdout + "\n")
        self.cli("A", "lease", "box", "acquire")
        self.assertIn("NOT checked", self.cli("A", "lease", "box", "release", "--result", "pass", "--state", " ",
                                              ok=False).stderr)
        self.assertIn("held by", self.cli("A", "lease", "box", "status").stdout)  # still held after both refusals
        self.cli("A", "lease", "box", "release", "--result", "pass",
                 "--state", "stack stopped (`inv status`: nothing running)")
        self.assertIn("release: [box] pass | state: stack stopped (`inv status`: nothing running)",
                      self.cli("A", "ledger", "ls", "--resource", "box").stdout)

    def test_durations_aliases_and_full_posts(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        out = self.cli("A", "lease", "box", "acquire", "--ttl", "2h").stdout
        self.assertIn("acquired box for 120m", out)
        self.assertIn("renew --ttl 2h", out)
        self.cli("A", "lease", "box", "renew", "--minutes", "1h30m")
        with self.db() as db:
            left = db.execute("SELECT expires FROM leases").fetchone()[0] - time.time()
        self.assertAlmostEqual(left / 60, 90, delta=1)
        self.assertIn("not a duration", self.cli("A", "lease", "box", "renew", "--ttl", "soon", ok=False).stderr)
        self.cli("B", "lease", "box", "join", "--est", "45m", "--purpose", "evals")
        self.cli("B", "lease", "box", "kick", "--reason", "user said so")
        self.cli("A", "post", "x" * 500)
        got = self.hook("B", "prompt", prompt="?")
        post_id = int(got.split("feed --id ")[1].split("`")[0])
        self.assertIn("x" * 500, self.cli("B", "feed", "--id", str(post_id)).stdout)

    def test_shared_db_writes_are_ledgered_and_flagged_at_release(self):
        self.hook("A", "session-start")
        self.cli("A", "lease", "box", "acquire")
        write = "psql demo -c 'UPDATE users SET has_access=1 WHERE id=2'"
        got = self.hook("A", "post-tool", adapters="demo", tool_name="Bash", tool_input={"command": write})
        self.assertIn("wrote to the shared demo-db", got)
        read = "psql demo -c 'select count(*) from users'"
        self.assertEqual(self.hook("A", "post-tool", adapters="demo", tool_name="Bash", tool_input={"command": read}), "")
        out = self.cli("A", "lease", "box", "release", "--result", "pass", "--state", "NOT checked").stdout
        self.assertIn("warning: 1 write(s) to demo-db with no ledger entry", out)
        self.assertIn("write: [demo-db] psql demo", self.cli("A", "ledger", "ls").stdout)
        self.cli("A", "lease", "box", "acquire")
        self.hook("A", "post-tool", adapters="demo", tool_name="Bash", tool_input={"command": write})
        self.cli("A", "ledger", "add", "granted user 2 access", "--resource", "demo-db", "--rollback", "set it to 0")
        self.assertNotIn("warning", self.cli("A", "lease", "box", "release", "--result", "pass", "--state", "NOT checked").stdout)

    def test_posts_reach_only_the_sessions_they_concern(self):
        for s in "ABC":
            self.hook(s, "session-start")
        release = ("release", "--result", "pass", "--state", "NOT checked")
        # C has used the stack and works on AI-77; B has done neither.
        self.cli("C", "lease", "demo-stack", "acquire", adapters="demo")
        self.cli("C", "lease", "demo-stack", *release, adapters="demo")
        self.hook("C", "prompt", prompt="take AI-77")
        self.hook("B", "prompt", prompt="?")
        self.cli("A", "lease", "demo-stack", "acquire", "--purpose", "e2e", adapters="demo")
        self.cli("A", "ledger", "add", "stamped 0042", "--resource", "demo-db")
        self.cli("A", "lease", "ticket:AI-77", "acquire")
        self.cli("A", "lease", "ticket:AI-88", "acquire")
        self.cli("A", "post", "dev is broken")
        b_got = self.hook("B", "prompt", adapters="demo", prompt="?")
        self.assertIn("1 new post", b_got)
        self.assertIn("dev is broken", b_got)
        c_got = self.hook("C", "prompt", adapters="demo", prompt="?")
        for want in ("acquired demo-stack", "stamped 0042", "acquired ticket:AI-77", "dev is broken"):
            self.assertIn(want, c_got)
        self.assertNotIn("AI-88", c_got)
        self.assertIn("acquired ticket:AI-88", self.cli("B", "feed").stdout)
        digest = self.hook("B", "session-start", source="resume")
        self.assertIn("dev is broken", digest)
        self.assertNotIn("acquired", digest)
        # B hears what changed when it takes the stack itself; a ticket's claim has no shared state.
        self.cli("A", "lease", "demo-stack", *release, adapters="demo")
        self.assertIn("[demo-db] stamped 0042", self.cli("B", "lease", "demo-stack", "acquire", adapters="demo").stdout)
        self.assertNotIn("stamped", self.cli("B", "lease", "ticket:AI-99", "acquire", adapters="demo").stdout)

    def test_an_opened_pr_reaches_sessions_in_its_repo(self):
        main = self.repo("main", "dev")
        tree = main / ".claude" / "worktrees" / "x"
        subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "-b", "feat/x", str(tree)], check=True)
        other = self.repo("other", "dev")
        self.hook("A", "session-start")
        self.hook("B", "session-start", cwd=str(main))
        self.hook("C", "session-start", cwd=str(other))
        self.hook("A", "post-tool", tool_name="Bash", tool_input={"command": f"pr-flow -C {tree}/. open --body-file f"},
                  tool_response={"stdout": "https://github.com/o/r/pull/9\n", "stderr": ""})
        self.assertIn("opened https://github.com/o/r/pull/9", self.hook("B", "prompt", cwd=str(main), prompt="?"))
        self.assertEqual(self.hook("C", "prompt", cwd=str(other), prompt="?"), "")
        # Without `-C` it is the repo the command runs in, not the one the session edited last.
        for n, (cwd, command) in enumerate((
            (main, "gh pr create --fill"),
            (other, f"cd '{main}' && gh pr create --fill"),
            (main, "cd mod && gh pr create --fill"),  # the hook's cwd may already be in there
            (main, f"gh pr create --fill; cd {other} && git status"),
            (main, f"gh pr create --body 'To test: cd {other} && make'"),
            (main, f"pr-flow open --title 'cd {other}'"),
            (other, f"cd {other} && git pull; pr-flow -C {main} open --body 'then pr-flow -C {other} watch'"),
        ), 20):
            self.hook("A", "session-start", cwd=str(cwd))
            self.hook("A", "post-tool", cwd=str(cwd), tool_name="Write", tool_input={"file_path": str(other / "x.md")})
            self.hook("A", "prompt", cwd=str(cwd), prompt="open the PR")
            self.hook("A", "post-tool", cwd=str(cwd), tool_name="Bash", tool_input={"command": command},
                      tool_response={"stdout": f"https://github.com/o/r/pull/{n}"})
            self.assertIn(f"pull/{n}", self.hook("B", "prompt", cwd=str(main), prompt="?"), command)
            self.assertEqual(self.hook("C", "prompt", cwd=str(other), prompt="?"), "", command)
        with self.db() as db:  # a post by a session that runs an older version says no repo
            db.execute("UPDATE posts SET repo = NULL")
            db.execute("UPDATE sessions SET feed_cursor = 0 WHERE id = 'sid-C'")
        self.assertIn("pull/9", self.hook("C", "prompt", cwd=str(other), prompt="?"))

    def test_opened_ledger_item_needs_an_invoked_command(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        a_name = self.cli("A", "whoami").stdout.split()[0]
        cases = [
            ("pr-flow open --body-file f", True),
            ("pr-flow -C /p open --body-file f", True),
            ("gh pr create --fill", True),
            ("gh -R o/r pr create --fill", True),
            ("cd x && pr-flow -C y open --body-file f", True),
            ("GH_TOKEN=t gh pr create --fill", True),
            ("cat <<'EOF' > n.md\nran pr-flow open earlier\nEOF", False),
            ("cat <<EOF\ngh pr create\nEOF\nls", False),
            ('echo "pr-flow open and gh pr create"', False),
            ("printf 'a; pr-flow open x'", False),
            ("grep 'gh pr create' notes.md", False),
        ]
        for n, (command, opens) in enumerate(cases, start=100):
            url = f"https://github.com/o/r/pull/{n}"
            self.hook("A", "post-tool", tool_name="Bash", tool_input={"command": command},
                      tool_response={"stdout": url + "\n", "stderr": ""})
            got = self.cli("B", "feed").stdout
            self.assertEqual(f"{a_name}: [pr] opened {url}" in got, opens, command)

    def repo(self, name, branch):
        path = self.home / name
        path.mkdir()
        git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "init", "-q", "-b", branch], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        return path

    def test_overview_history_and_find(self):
        wt = self.repo("wt", "fix/ai-3217-reads")
        other = self.repo("other", "feat/docs")
        self.hook("A", "session-start", transcript_path="/t/A.jsonl")
        self.hook("B", "session-start")
        a_name = self.cli("A", "whoami").stdout.split()[0]
        self.hook("A", "prompt", cwd=str(wt), prompt="fix AI-3217, see https://github.com/o/r/pull/44083")
        self.hook("A", "post-tool", tool_name="Edit", tool_input={"file_path": str(other / "README.md")})
        self.hook("A", "post-tool", tool_name="Bash", tool_input={"command": "gh pr create --fill"},
                  tool_response={"stdout": "https://github.com/o/r/pull/9\n", "stderr": ""})
        self.assertIn(f"{a_name}: [pr] opened https://github.com/o/r/pull/9", self.cli("B", "feed").stdout)
        who = self.cli("B", "who").stdout
        self.assertIn("last ask: fix AI-3217", who)
        self.assertIn("https://github.com/o/r/pull/9", who)
        self.cli("A", "doing", "AI-3217: stream reads")
        self.assertIn("doing: AI-3217: stream reads", self.cli("B", "who").stdout)
        self.cli("A", "lease", "ticket:AI-3217", "acquire", "--purpose", "factory: finish")
        self.assertIn(f"ticket:AI-3217: held by {a_name}", self.cli("B", "find", "AI-3217").stdout.splitlines()[0])
        self.procs["A"].kill()
        self.procs["A"].wait()
        found = self.cli("B", "find", "AI-3217").stdout
        self.assertNotIn("held by", found, "a dead holder's lease is no claim")
        self.assertIn(f"{a_name} (ended", found)
        self.assertIn(a_name, self.cli("B", "find", "feat/docs").stdout)
        self.assertIn("no session touched", self.cli("B", "find", "AI-9999").stdout)
        shown = self.cli("B", "show", a_name).stdout
        for want in ("ended", "transcript: /t/A.jsonl", "branch: wt@fix/ai-3217-reads", "worktree: " + str(other.resolve()),
                     "pr: https://github.com/o/r/pull/44083", "ticket: AI-3217", "[pr] opened"):
            self.assertIn(want, shown)
        self.assertNotIn("prompt: fix", shown)
        self.assertIn("prompt: fix AI-3217", self.cli("B", "show", a_name, "--prompts").stdout)
        self.assertIn(a_name, self.cli("B", "show", "sid-A").stdout)  # by id prefix
        self.assertIn("doing: AI-3217: stream reads", shown)  # a status change is history too

    def test_status_nudges_and_quiet_sessions(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        self.assertNotIn("your status", self.hook("A", "prompt", prompt="hi"))  # too new to nag
        with self.db() as db:
            db.execute("UPDATE sessions SET started_at = started_at - 1200")
        self.assertNotIn("your status", self.hook("A", "prompt", prompt="review https://github.com/o/r/pull/7"))
        self.hook("A", "prompt", prompt="x", cwd=str(self.repo("one", "feat/one")))
        self.assertIn("your status is not set", self.hook("A", "prompt", prompt="go", cwd=str(self.repo("two", "feat/two"))))
        self.assertNotIn("your status", self.hook("A", "prompt", prompt="again"))  # hourly at most
        self.cli("A", "doing", "AI-1: thing")
        with self.db() as db:
            db.execute("UPDATE sessions SET nudged_at = NULL")
            db.execute("UPDATE activity SET ts = ts - 60")
        self.assertNotIn("your status", self.hook("A", "prompt", prompt="more"))
        self.assertNotIn("your status", self.hook("A", "prompt", prompt="now AI-22 please"))
        self.assertIn("still says 'AI-1: thing'", self.hook("A", "prompt", prompt="?", cwd=str(self.repo("three", "feat/3"))))
        self.cli("B", "lease", "box", "acquire", "--purpose", "e2e for PR 7")
        self.assertIn("doing: e2e for PR 7", self.cli("A", "who").stdout)
        with self.db() as db:
            db.execute("UPDATE sessions SET last_seen = last_seen - 30000 WHERE id = 'sid-A'")
        self.cli("B", "lease", "box", "release", "--result", "pass", "--state", "NOT checked")
        out = self.cli("B", "who").stdout
        self.assertIn("+1 quiet for over 6h", out)
        self.assertIn("AI-1: thing", self.cli("B", "who", "--all").stdout)

    def test_a_status_is_outdated_only_by_a_branch_that_is_new_to_the_session(self):
        one, two, sub = (self.repo(name, f"feat/{name}") for name in ("one", "two", "sub"))
        def edit(repo, **payload):
            self.hook("A", "post-tool", tool_name="Write", tool_input={"file_path": str(repo / "x.py")}, **payload)
        def nudge():
            with self.db() as db:
                db.execute("UPDATE sessions SET nudged_at = NULL, started_at = started_at - 1200")
            got = self.hook("A", "prompt", prompt="go on")
            with self.db() as db:
                db.execute("UPDATE activity SET ts = ts - 60")
            return got
        self.hook("A", "session-start")
        edit(sub, agent_id="a1")
        self.assertIn("sub@feat/sub", self.cli("B", "who").stdout, "a session outside git shows where its subagent works")
        edit(one)
        self.assertEqual(nudge(), "", "one branch of its own, one of its subagent")
        edit(two)
        self.cli("A", "doing", "one and two")
        nudge()
        for repo, who in ((one, {}), (two, {}), (self.repo("sub2", "feat/sub2"), {"agent_id": "a1"})):
            edit(repo, **who)
            self.assertEqual(nudge(), "", repo)
        self.assertIn("two@feat/two", self.cli("B", "who").stdout)
        self.assertIn("work-sid-", self.cli("B", "find", "feat/sub2").stdout, "its subagents' branches are still found")
        three = self.repo("three", "feat/three")
        edit(three, agent_id="a1")
        self.assertEqual(nudge(), "")
        edit(three)  # the session follows its subagent there
        self.assertIn("still says 'one and two'", nudge())
        self.assertIn("three@feat/three", self.cli("B", "who").stdout)

    def test_dead_or_expired_holder_is_taken_over(self):
        self.pids["C"] = dead_pid()
        for s in "ABC":
            self.hook(s, "session-start")
        self.cli("C", "lease", "box", "acquire")
        self.assertIn("took over from", self.cli("A", "lease", "box", "acquire").stdout)
        with self.db() as db:
            db.execute("UPDATE leases SET expires = ?", (time.time() - 1,))
        self.assertIn("took over from", self.cli("B", "lease", "box", "acquire").stdout)
        with self.db() as db:
            db.execute("UPDATE leases SET expires = ?", (time.time() - 1,))
        self.assertIn("your box lease expired", self.hook("B", "prompt", prompt="?"))

    def test_clear_replaces_the_session_and_releases_its_leases(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        self.cli("A", "lease", "box", "acquire", "--purpose", "proof")
        self.hook("A", "session-start", source="resume")  # the same session again ends nothing
        self.assertIn("held by", self.cli("B", "lease", "box", "status").stdout)
        self.hook("A2", "session-start", source="clear")  # a new session in A's process
        self.assertIn("holder session was replaced", self.cli("B", "feed").stdout)
        self.assertIn("box: free", self.cli("B", "lease", "box", "status").stdout)
        with self.db() as db:
            self.assertEqual(db.execute("SELECT end_reason FROM sessions WHERE id = 'sid-A'").fetchone()[0], "replaced")

    def test_ledger_rollback(self):
        self.hook("A", "session-start")
        self.cli("A", "ledger", "add", "set has_access=1 for user 10", "--rollback", "set it back to 0", "--resource", "demo-db")
        out = self.cli("A", "ledger", "ls").stdout
        self.assertIn("[demo-db] set has_access=1", out)
        self.assertIn("rollback: set it back to 0", out)

    def pre_tool(self, who, command, cwd, **payload):
        data = {"session_id": f"sid-{who}", "cwd": str(cwd), "tool_name": "Bash", "tool_input": {"command": command}, **payload}
        out = subprocess.run([sys.executable, str(BIN), "hook", "pre-tool"], input=json.dumps(data),
                             capture_output=True, text=True, env=self.env(who, "demo"), cwd=self.cwd)
        self.assertEqual(out.returncode, 0, out.stderr)
        if not out.stdout.strip():
            return "allow"
        return json.loads(out.stdout)["hookSpecificOutput"].get("permissionDecision", "allow")  # allow + a warning

    def test_stack_commands_need_the_lease(self):
        demo = self.cwd / "demo"
        demo.mkdir()
        (demo / ".demo-root").touch()
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        start = "make up"
        self.assertEqual(self.pre_tool("A", start, demo), "deny")
        self.assertIn("deny: [demo-stack] starts or stops: make up", self.cli("A", "ledger", "ls").stdout)
        self.assertEqual(self.pre_tool("A", "git status", demo), "allow")
        self.assertEqual(self.pre_tool("A", start, self.cwd), "allow")  # the resource doesn't live here
        self.cli("A", "lease", "demo-stack", "acquire", "--purpose", "e2e")
        self.assertIn("demo-stack: held by", self.cli("A", "stack", "status", adapters="demo").stdout)
        self.assertEqual(self.pre_tool("A", start, demo), "allow")
        self.assertEqual(self.pre_tool("B", "make migrate", demo), "deny")
        with self.db() as db:
            db.execute("UPDATE leases SET expires = ?", (time.time() + 60,))
        self.hook("A", "post-tool", tool_name="Bash", tool_input={"command": "ls"})
        with self.db() as db:
            expires = db.execute("SELECT expires FROM leases").fetchone()[0]
        self.assertGreater(expires, time.time() + 50 * 60, "a holder's tool call renews the lease")
        with self.db() as db:
            db.execute("UPDATE leases SET expires = ?", (time.time() - 1,))
        self.hook("A", "post-tool", tool_name="Bash", tool_input={"command": "ls"})
        self.assertEqual(self.pre_tool("A", start, demo), "deny", "an expired lease is not revived")

    # ------------------------------------------------------------ pi and dsh

    def test_a_command_may_take_the_lease_and_then_start_the_stack(self):
        demo = self.cwd / "demo"
        demo.mkdir()
        (demo / ".demo-root").touch()
        self.hook("A", "session-start")
        adapter = self.home / "state" / "adapters" / "demo.py"
        adapter.write_text(DEMO_ADAPTER.replace('.get(command.strip())', '.get("make up" if "make up" in command else "")'))
        take = "switchboard stack acquire --purpose 'e2e; login'"
        for command, want in (
            (f"{take} && make up", "allow"),
            ("python3 /p/bin/switchboard lease demo-stack wait && cd x && make up 2>&1 | tail -3", "allow"),
            (f"{take}; make up", "deny"),  # runs without the lease when the acquire fails, like the next five
            (f"{take} && true || make up", "deny"),
            (f"{take} && make up --force", "allow"),
            (f"{take} --for-user && make up", "deny"),  # then the user holds it
            (f"{take} --for && make up", "deny"),
            (f"{take} | tail -1 && make up", "deny"),
            (f"{take} && true\nmake up", "deny"),
            (f"{take} && true & make up", "deny"),
            ("switchboard stack acquire --help && make up", "deny"),
            ('switchboard stack acquire --purpose "$(make up)" && true', "deny"),
            ("switchboard lease other acquire && make up", "deny"),
            ("switchboard stack status && make up", "deny"),
            ("make up && switchboard stack acquire && true", "deny"),
        ):
            self.assertEqual(self.pre_tool("A", command, demo), want, command)

    def test_pi_and_dsh_hooks_and_cli_name_the_same_session(self):
        self.hook("B", "session-start", harness="pi")
        self.hook("C", "session-start", harness="dsh")
        self.assertIn(f"session=sid-B  pid={self.pids['B']}", self.cli("B", "whoami", harness="pi").stdout)
        self.assertIn("session=sid-C  pid=-", self.cli("C", "whoami", harness="dsh").stdout)
        with self.db() as db:
            rows = db.execute("SELECT id, harness FROM sessions ORDER BY id").fetchall()
        self.assertEqual(rows, [("sid-B", "pi"), ("sid-C", "dsh")])

    def test_pi_session_names_come_from_the_id_tail(self):
        # pi ids are UUIDv7, so their first chars repeat; "sid-B"/"sid-B2" share theirs too.
        self.hook("B", "session-start", harness="pi")
        with self.db() as db:
            name = db.execute("SELECT name FROM sessions WHERE id = 'sid-B'").fetchone()[0]
        self.assertTrue(name.endswith("-id-B"), name)

    def test_a_dsh_subagent_gets_no_session_row(self):
        self.hook("C", "session-start", harness="dsh", agent_id="sid-C")
        self.hook("C", "post-tool", harness="dsh", agent_id="sid-C", tool_name="Bash", tool_input={"command": "ls"})
        with self.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sessions WHERE id = 'sid-C'").fetchone())

    def test_a_claude_subagent_is_still_gated_as_its_parent(self):
        demo = self.cwd / "demo"
        demo.mkdir()
        (demo / ".demo-root").touch()
        self.hook("A", "session-start")
        self.assertEqual(self.pre_tool("A", "make up", demo, agent_id="sub-1"), "deny")

    def test_pi_and_dsh_sessions_ignore_the_pid_of_a_claude_they_run_under(self):
        self.hook("A", "session-start")
        self.cli("A", "lease", "box", "acquire", "--purpose", "proof")
        self.hook("B", "session-start", harness="pi", inside="A")
        self.hook("C", "session-start", harness="dsh", inside="A")
        self.assertIn("box: held by", self.cli("A", "lease", "box", "status").stdout)
        with self.db() as db:
            pids = dict(db.execute("SELECT id, pid FROM sessions").fetchall())
        self.assertEqual(pids, {"sid-A": self.pids["A"], "sid-B": self.pids["B"], "sid-C": None})

    def test_a_new_pi_session_replaces_the_last_one_in_its_process(self):
        self.hook("B", "session-start", harness="pi")
        self.cli("B", "lease", "box", "acquire", "--purpose", "proof", harness="pi")
        self.hook("B2", "session-start", harness="pi")  # /new in the same pi process
        self.assertIn("box: free", self.cli("A", "lease", "box", "status").stdout)

    def test_dsh_sessions_never_replace_one_another(self):
        self.hook("C", "session-start", harness="dsh")
        self.cli("C", "lease", "box", "acquire", "--purpose", "proof", harness="dsh")
        self.hook("C2", "session-start", harness="dsh")  # another session on the same dsh server
        self.assertIn("box: held by", self.cli("A", "lease", "box", "status").stdout)

    def test_a_message_to_a_dsh_session_waits_for_its_next_prompt_or_tool_call(self):
        self.hook("A", "session-start")
        self.hook("C", "session-start", harness="dsh")
        c_name = self.cli("C", "whoami", harness="dsh").stdout.split()[0]
        out = self.cli("A", "post", "heads-up", "--to", c_name).stdout
        self.assertIn("sees this at its next prompt or tool call, or before its current turn ends", out)

    # ------------------------------------------------------------ audit regressions

    def test_nested_pi_and_dsh_cli_use_own_session_id(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start", harness="pi", inside="A")
        self.hook("C", "session-start", harness="dsh", inside="A")
        self.assertIn("session=sid-B", self.cli("B", "whoami", harness="pi", inside="A").stdout)
        self.assertIn("session=sid-C", self.cli("C", "whoami", harness="dsh", inside="A").stdout)

    def test_agy_sessions_are_pidless_isolated_and_receive_direct_posts(self):
        self.hook("A", "session-start")
        self.hook("C", "session-start", harness="agy", inside="A")
        self.cli("C", "lease", "box", "acquire", "--purpose", "proof", harness="agy", inside="A")
        self.hook("C2", "session-start", harness="agy")  # another conversation on the same agy server
        self.assertIn("box: held by", self.cli("A", "lease", "box", "status").stdout)
        self.assertIn("session=sid-C", self.cli("C", "whoami", harness="agy", inside="A").stdout)
        with self.db() as db:
            rows = dict(db.execute("SELECT id, harness || ':' || coalesce(pid, 'none') FROM sessions").fetchall())
        self.assertEqual(rows["sid-C"], "agy:none")
        self.assertEqual(rows["sid-C2"], "agy:none")
        c_name = self.cli("C", "whoami", harness="agy").stdout.split()[0]
        out = self.cli("A", "post", "heads-up agy", "--to", c_name).stdout
        self.assertIn("sees this at its next prompt or tool call, or before its current turn ends", out)
        delivered = self.hook("C", "prompt", harness="agy", prompt="next turn")
        self.assertIn("heads-up agy", delivered)

    @unittest.skipUnless(os.path.isdir("/proc/self"), "reads /proc/<pid>/environ")
    def test_claude_launched_from_dsh_or_pi_uses_its_own_session_id(self):
        for harness, var in (
            ("dsh", "DSH_SESSION_ID"),
            ("pi", "PI_SESSION_ID"),
            ("agy", "ANTIGRAVITY_CONVERSATION_ID"),
        ):
            with self.subTest(harness=harness):
                # The Claude process was itself started inside the outer session, so it has that id.
                claude = subprocess.Popen(["sleep", "600"], env={**os.environ, var: "sid-outer"})
                self.addCleanup(claude.wait)
                self.addCleanup(claude.kill)
                env = {**self.env("A"), "CLAUDE_PID": str(claude.pid), var: "sid-outer"}
                out = subprocess.run([sys.executable, str(BIN), "whoami"], capture_output=True, text=True,
                                     env=env, cwd=self.cwd)
                self.assertIn("session=sid-A", out.stdout, out.stderr)

    def test_expired_lease_reminder_names_commands_that_still_work(self):
        self.hook("A", "session-start")
        self.cli("A", "lease", "box", "acquire", "--purpose", "t")
        with self.db() as db:
            db.execute("UPDATE leases SET expires = 1")
        reminder = self.hook("A", "prompt", prompt="hi")
        self.assertIn("acquire it again or release it", reminder)
        self.cli("A", "lease", "box", "renew", ok=False)
        self.cli("A", "lease", "box", "acquire", "--purpose", "t")

    def test_claude_subagent_post_tool_does_not_steal_parent_posts(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        a_name = self.cli("A", "whoami").stdout.split()[0]
        self.cli("B", "post", "important for parent", "--to", a_name)
        self.cli("B", "post", "broadcast for parent")
        sub_out = self.hook("A", "post-tool", agent_id="sub-1", tool_name="Read", tool_input={"file_path": "x"})
        self.assertEqual(sub_out, "")
        parent_out = self.hook("A", "post-tool", tool_name="Read", tool_input={"file_path": "x"})
        self.assertIn("important for parent", parent_out)
        self.assertIn("broadcast for parent", parent_out)

    def test_direct_post_preserved_when_many_broadcasts_follow(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        b_name = self.cli("B", "whoami").stdout.split()[0]
        self.cli("A", "post", "direct ping for B", "--to", b_name)
        for i in range(10):
            self.cli("A", "post", f"broadcast {i}")
        got = self.hook("B", "prompt", prompt="?")
        self.assertIn("direct ping for B", got)
        self.assertIn("broadcast 9", got)
        self.assertIn("3 older", got)
        self.assertLess(got.index("direct ping for B"), got.index("broadcast 9"))

    def test_a_short_feed_does_not_mark_a_direct_post_it_left_out_as_read(self):
        for s in "AB":
            self.hook(s, "session-start")
        self.cli("A", "post", "stop your server", "--to", self.cli("B", "whoami").stdout.split()[0])
        for i in range(3):
            self.cli("A", "post", f"broadcast {i}")
        self.assertNotIn("stop your server", self.cli("B", "feed", "-n", "2").stdout)
        self.assertIn("stop your server", self.hook("B", "prompt", prompt="?"))
        self.cli("A", "post", "seen in the feed")
        self.cli("B", "feed", "-n", "1")
        self.assertEqual(self.hook("B", "prompt", prompt="?"), "", "what the feed showed is read")

    def test_expired_lease_warning_throttled_and_multiple_leases_shown(self):
        self.hook("A", "session-start")
        self.cli("A", "lease", "box1", "acquire")
        self.cli("A", "lease", "box2", "acquire")
        who = self.cli("A", "who").stdout
        self.assertIn("holds box1, box2", who)
        with self.db() as db:
            db.execute("UPDATE leases SET expires = ?", (time.time() - 1,))
        first = self.hook("A", "prompt", prompt="?")
        self.assertIn("your box1 lease expired", first)
        self.assertIn("your box2 lease expired", first)
        second = self.hook("A", "post-tool", tool_name="Read", tool_input={"file_path": "x"})
        self.assertNotIn("lease expired", second)

    def test_fmt_post_is_viewer_aware(self):
        for s in "ABC":
            self.hook(s, "session-start")
        a_name = self.cli("A", "whoami").stdout.split()[0]
        b_name = self.cli("B", "whoami").stdout.split()[0]
        self.cli("A", "post", "private to B", "--to", b_name)
        a_feed = self.cli("A", "feed").stdout
        self.assertIn(f"→ {b_name} #", a_feed)
        self.assertNotIn("→ you", a_feed)
        b_feed = self.cli("B", "feed").stdout
        self.assertIn("→ you #", b_feed)
        c_feed = self.cli("C", "feed", "--all").stdout
        self.assertIn(f"→ {b_name} #", c_feed)
        self.assertNotIn("→ you", c_feed)
        c_show = self.cli("C", "show", a_name).stdout
        self.assertIn(f"→ {b_name} #", c_show)
        self.assertNotIn("→ you", c_show)

    def test_dead_session_liveness_in_find_and_show(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        a_name = self.cli("A", "whoami").stdout.split()[0]
        self.hook("A", "prompt", prompt="working on AI-777")
        self.procs["A"].kill()
        self.procs["A"].wait()
        # Without running `who` first, find and show must reconcile A's dead pid.
        self.assertIn(f"{a_name} (ended", self.cli("B", "find", "AI-777").stdout)
        self.assertIn("ended", self.cli("B", "show", a_name).stdout)

    def test_track_tool_list_response_and_relative_file_path(self):
        other = self.repo("relrepo", "feat/rel")
        self.hook("A", "session-start")
        a_name = self.cli("A", "whoami").stdout.split()[0]
        self.hook("A", "post-tool", tool_name="Bash", tool_input={"command": "gh pr create --fill"},
                  tool_response=["unexpected", "list"])
        self.hook("A", "post-tool", cwd=str(other), tool_name="Edit", tool_input={"file_path": "README.md"})
        shown = self.cli("A", "show", a_name).stdout
        self.assertIn(f"worktree: {other.resolve()}", shown)

    def test_like_wildcards_are_escaped_in_find_and_find_session(self):
        self.hook("A", "session-start")
        self.hook("B", "session-start")
        a_name = self.cli("A", "whoami").stdout.split()[0]
        b_name = self.cli("B", "whoami").stdout.split()[0]
        self.cli("A", "post", "100% done alpha_beta")
        self.cli("B", "post", "100x done alphaxbeta")
        pct = self.cli("A", "find", "100%").stdout
        self.assertIn(a_name, pct)
        self.assertNotIn(b_name, pct)
        under = self.cli("A", "find", "alpha_beta").stdout
        self.assertIn(a_name, under)
        self.assertNotIn(b_name, under)
        self.cli("A", "show", "sid_", ok=False)  # '_' must not match '-' in 'sid-A'

    def test_renew_est_alias_ttl_zero_rejected_and_wait_expired(self):
        self.hook("A", "session-start")
        self.assertIn("greater than 0", self.cli("A", "lease", "box", "acquire", "--ttl", "0", ok=False).stderr)
        self.cli("A", "lease", "box", "acquire")
        self.assertIn("greater than 0", self.cli("A", "lease", "box", "renew", "--ttl", "0", ok=False).stderr)
        self.cli("A", "lease", "box", "renew", "--est", "45m")
        with self.db() as db:
            left = db.execute("SELECT expires FROM leases WHERE resource = 'box'").fetchone()[0] - time.time()
        self.assertAlmostEqual(left / 60, 45, delta=1)
        with self.db() as db:
            db.execute("UPDATE leases SET expires = ? WHERE resource = 'box'", (time.time() - 1,))
        self.assertIn("don't hold an active lease", self.cli("A", "lease", "box", "renew", ok=False).stderr)
        self.assertIn("join the box queue first", self.cli("A", "lease", "box", "wait", "--timeout", "0", ok=False).stderr)

    def test_gate_cd_bypass_multi_adapter_message_and_broken_adapter_isolation(self):
        demo = self.cwd / "demo"
        demo.mkdir()
        (demo / ".demo-root").touch()
        regex_adapter = """
import os, re
RESOURCE = "demo-stack"
def applies(cwd): return os.path.exists(os.path.join(cwd, ".demo-root"))
def probe(): return {"running": False, "summary": "stopped", "served_from": [], "facts": {}}
def classify(command): return "starts or stops" if re.search(r"\\bmake\\s+up\\b", command) else None
"""
        second_adapter = """
RESOURCE = "other-stack"
def applies(cwd): return False
def probe(): return {"running": False, "summary": "stopped", "served_from": [], "facts": {}}
def classify(command): return None
"""
        broken_adapter = """
RESOURCE = "broken-stack"
def applies(cwd): raise RuntimeError("boom applies")
def probe(): raise RuntimeError("boom probe")
def classify(command): raise RuntimeError("boom classify")
def warn(command, cwd): raise RuntimeError("boom warn")
def shared_writes(command): raise RuntimeError("boom writes")
"""
        (self.home / "state" / "adapters" / "demo.py").write_text(regex_adapter)
        (self.home / "state" / "adapters" / "other.py").write_text(second_adapter)
        (self.home / "state" / "adapters" / "broken.py").write_text(broken_adapter)
        self.hook("A", "session-start")
        # cd into demo from outside must still be denied
        data = {"session_id": "sid-A", "cwd": str(self.cwd), "tool_name": "Bash",
                "tool_input": {"command": "cd demo && make up"}}
        out = subprocess.run([sys.executable, str(BIN), "hook", "pre-tool"], input=json.dumps(data),
                             capture_output=True, text=True, env=self.env("A", "demo,other,broken"), cwd=self.cwd)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout)["hookSpecificOutput"]
        self.assertEqual(res["permissionDecision"], "deny")
        self.assertIn("switchboard lease demo-stack acquire", res["permissionDecisionReason"])
        # broken adapter must not crash post-tool either
        self.hook("A", "post-tool", adapters="broken", tool_name="Bash", tool_input={"command": "echo hi"})

    def test_claude_env_file_quotes_session_id(self):
        env_file = self.home / "claude.env"
        env = self.env("A")
        env["CLAUDE_ENV_FILE"] = str(env_file)
        data = {"session_id": "sid;touch /tmp/pwn", "cwd": str(self.cwd)}
        out = subprocess.run([sys.executable, str(BIN), "hook", "session-start"], input=json.dumps(data),
                             capture_output=True, text=True, env=env, cwd=self.cwd)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("export SWITCHBOARD_SESSION_ID='sid;touch /tmp/pwn'\n", env_file.read_text())


class InProcess(unittest.TestCase):
    """Paths that need a running stack, driven in-process with the probe faked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("CLAUDE", "SWITCHBOARD", "PI_", "DSH_", "ANTIGRAVITY_"))
        }
        env.update(
            SWITCHBOARD_HOME=self.tmp.name,
            SWITCHBOARD_ADAPTERS="none",
            SWITCHBOARD_CLAUDE_SESSIONS=self.tmp.name + "/none",
        )
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        loader = SourceFileLoader("switchboard_bin", str(MODULE))
        self.sb = importlib.util.module_from_spec(importlib.util.spec_from_loader("switchboard_bin", loader))
        loader.exec_module(self.sb)
        self.db = self.sb.connect()
        self.a = self.sb.upsert_session(self.db, "sid-A", self.tmp.name, os.getpid())
        self.b = self.sb.upsert_session(self.db, "sid-B", self.tmp.name, os.getpid())
        self.facts = {"running": True, "summary": "running from /w", "served_from": ["/w"],
                      "facts": {"ai-agents alembic": "aaa"}}
        self.sb.observe = lambda _resource: self.facts

    def test_release_flags_a_changed_alembic_stamp_and_the_next_holder_adopts(self):
        self.sb.try_acquire(self.db, "box", self.a, "seed", None)
        self.facts["facts"] = {"ai-agents alembic": "bbb"}
        warnings = self.sb.release_warnings(self.db, self.a, "box", self.sb.lease_row(self.db, "box"), self.facts)
        self.assertEqual(warnings, ["ai-agents alembic changed aaa -> bbb during this lease; restore it or say why it stays"])
        self.db.execute("DELETE FROM leases")
        self.sb.ledger(self.db, self.a, "release", "pass; left running: native", "box")
        mismatch = self.sb.reality_lines(self.db, "box", self.facts, None)[-1]
        self.assertIn("last held by", mismatch)
        self.assertIn("left running: native", mismatch)
        ok, note = self.sb.try_acquire(self.db, "box", self.b, "e2e", None)
        self.assertTrue(ok)
        self.assertIn(f"adopting what {self.a['name']} left running", note)
        direct = self.db.execute("SELECT body FROM posts WHERE to_session = 'sid-A'").fetchone()
        self.assertIn("which you left running", direct["body"])

    def test_a_wait_ends_when_its_session_left_the_queue(self):
        def lease(action):
            self.sb.cmd_lease(type("Args", (), {"resource": "box", "action": action, "est": 5, "purpose": "x", "timeout": 1})())
        def meanwhile(_seconds):
            lease("leave")
            self.db.execute("DELETE FROM leases")  # and B is done with it
        self.sb.try_acquire(self.db, "box", self.b, "b", None)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sid-A"}), mock.patch.object(time, "sleep", meanwhile):
            lease("join")
            with self.assertRaises(SystemExit) as end:
                lease("wait")
        self.assertEqual(end.exception.code, 2)
        self.assertIsNone(self.sb.lease_row(self.db, "box"))

    def test_a_post_reaches_only_one_of_two_hooks_that_run_at_once(self):
        for text in ("one", "two"):
            self.sb.post(self.db, self.b, text, to="sid-A")
        first, second = (self.db.execute("SELECT * FROM sessions WHERE id = 'sid-A'").fetchone() for _ in range(2))
        self.assertIn("2 new post", self.sb.deliver(self.db, first))
        self.sb.post(self.db, self.b, "three", to="sid-A")
        self.assertEqual(self.sb.deliver(self.db, second), "", "the other hook delivered them")
        self.assertIn("1 new post", self.sb.deliver(self.db, self.db.execute("SELECT * FROM sessions WHERE id = 'sid-A'").fetchone()), "three waits")

    def test_repo_root_of_checkouts_worktrees_and_removed_worktrees(self):
        root = self.sb.repo_root
        with tempfile.TemporaryDirectory() as tmp:
            tmp = os.path.realpath(tmp)
            main, tree = f"{tmp}/main", f"{tmp}/elsewhere"
            git = ["git", "-C", main, "-c", "user.name=t", "-c", "user.email=t@t"]
            subprocess.run(["git", "init", "-q", main], check=True)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
            subprocess.run([*git, "worktree", "add", "-q", "-b", "w", tree], check=True)
            self.assertEqual(root(tree), main)
            self.assertEqual(root(main), main)
        self.assertEqual(root("/gone/repo/.claude/worktrees/x"), "/gone/repo")
        self.assertIsNone(root(None))

    def test_a_run_inside_a_git_command_leaves_its_repo_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            config = Path(tmp, ".git", "config")
            before = config.read_text()
            subprocess.run([sys.executable, __file__, "InProcess.test_repo_root_of_checkouts_worktrees_and_removed_worktrees"],
                           env={**os.environ, "GIT_DIR": f"{tmp}/.git", "GIT_WORK_TREE": tmp}, capture_output=True, check=True)
            self.assertEqual(config.read_text(), before)
            self.assertFalse(list(Path(tmp, ".git", "refs", "heads").iterdir()), "no commit landed in it")

    def test_reality_lines_respects_path_boundary(self):
        self.db.execute("UPDATE sessions SET name = 'sess-alpha', cwd = '/w2' WHERE id = 'sid-A'")
        self.db.execute("UPDATE sessions SET name = 'sess-beta', cwd = '/w/sub' WHERE id = 'sid-B'")
        lines = self.sb.reality_lines(self.db, "box", self.facts, None)
        mismatch = lines[-1]
        self.assertIn("sess-beta", mismatch)
        self.assertNotIn("sess-alpha", mismatch)

    def test_release_does_not_delete_lease_taken_over_during_observe(self):
        self.sb.try_acquire(self.db, "box", self.a, "seed", None)
        # Simulate B taking over while A's observe() is running.
        def hijack(_resource):
            self.db.execute("UPDATE leases SET holder = ?, holder_name = ?, since = since + 10 WHERE resource = 'box'",
                            (self.b["id"], self.b["name"]))
            return self.facts
        self.sb.observe = hijack
        args = type("Args", (), {"resource": "box", "action": "release", "result": "done", "state": "NOT checked", "for_user": False})()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sid-A"}):
            with self.assertRaises(SystemExit) as ctx:
                self.sb.cmd_lease(args)
        self.assertEqual(ctx.exception.code, 2)
        lease = self.sb.lease_row(self.db, "box")
        self.assertIsNotNone(lease)
        self.assertEqual(lease["holder"], "sid-B")


if __name__ == "__main__":
    unittest.main()
