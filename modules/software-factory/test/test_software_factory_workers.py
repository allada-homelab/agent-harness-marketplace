"""scripts/workers.py against a stand-in `claude` that does what Claude Code 2.1.358 was seen doing: `--resume --bg`
starts a copy of a session whose process still runs, else wakes it; `stop` returns before the process has ended."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

GUARD = Path(__file__).resolve().parent.parent / "hooks" / "worker-guard.py"
PAUSE = GUARD.parent.parent / "bin" / "software-factory"
CLAUDE = """#!{python}
import json, os, subprocess, sys
from pathlib import Path
here, args = Path(__file__).parent, sys.argv[1:]
rows = json.loads((here / "rows.json").read_text())
with open(here / "ran.jsonl", "a") as f: f.write(json.dumps([os.getcwd(), *args]) + "\\n")
def keep(rows): (here / "rows.json").write_text(json.dumps(rows))
def runs(pid):   # Z: it has ended, and nobody has cleared it away yet
    return pid and subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout[:1] not in ("", "Z")
its = lambda row: args[1] in (row["id"], row["sessionId"])
if args[0] == "agents":
    if (here / "down").exists(): sys.exit("no daemon\\nis there")
    print(json.dumps(rows))
elif args[0] == "--bg": print("hm" if (here / "odd").exists() else f"backgrounded · new1 · {args[2]}")
elif args[0] == "stop":
    if (here / "stuck").exists(): sys.exit("no answer")
    for row in filter(its, rows):
        if row["state"] == "working": row["state"] = "stopped"
        row.pop("status", None)
        if pid := row.pop("pid", None):
            subprocess.Popen(["sh", "-c", f"exec >/dev/null 2>&1; sleep 0.5; kill {pid}"])
    keep(rows)
elif args[0] == "--resume":
    row = next(filter(its, rows))
    if (here / "copies").exists() or runs(int((here / "pid").read_text() or 0) if (here / "pid").exists() else 0):
        keep([*rows, {**row, "id": "copy1", "state": "working"}])
        print("note: it is already running, so this started a copy as copy1.\\nbackgrounded · copy1")
    else: print(f"note: woke session {row['id']} with its saved options\\nbackgrounded · {row['id']} · x")
elif args[0] == "rm":
    keep([row for row in rows if not its(row)])
    print(f"removed {args[1]}")
"""
BRIEF = """Work: Say hello to everybody.
Item: EX-12, Say hello, https://example.com/EX-12
Repo: octocat/hello, clone: {}
The user said:
2026-12-24 "do EX-12"
"""
PULL = {"url": "https://github.com/octocat/hello/pull/8", "tickets": []}   # what the watcher keeps of one


@pytest.fixture
def desk(load, world, monkeypatch, capsys):
    """A computer with the stand-in `claude`. `rows(...)`: the sessions it lists. `run(...)`: (exit code, what
    workers.py prints). `wrote(key, id, text)`: the next message in a transcript. `ran(verb)`: the last such call."""
    bin_ = world.tmp / "bin"
    for name, does in {"claude": CLAUDE.replace("{python}", sys.executable), "pr-flow": "#!/bin/sh\necho --into\n",
                       "switchboard": "#!/bin/sh\n"}.items():
        (bin_ / name).write_text(does)
        (bin_ / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:/usr/bin:/bin")
    calls = {"claude.ai Example": ["ListIssues", "GetIssue"]}
    on = [SimpleNamespace(toml={"read": {"calls": calls}}), SimpleNamespace(toml={})]
    monkeypatch.setattr(load("parts"), "active", lambda settings: on)
    monkeypatch.setattr(load("parts"), "wrong", lambda settings: [])
    world.settings(user='version = 1\n[on]\nparts = ["linear"]\n')
    workers = load("workers")
    ship = load("ship")
    clone = world.tmp / "code" / "hello"
    clone.mkdir(parents=True)
    log = world.claude / "projects" / "-code-hello"
    log.mkdir(parents=True)
    started = []

    def rows(*given):
        (bin_ / "rows.json").write_text(json.dumps(given))

    def row(key="EX-12", state="done", **more):
        """Its process, with `pid=True`, is one that really runs; nobody here is its parent, so it can end."""
        if more.get("pid"):
            leaves = "sleep 30 >/dev/null 2>&1 & echo $!"
            out = subprocess.run(["sh", "-c", leaves], capture_output=True, text=True).stdout
            more["pid"] = int(out)
            started.append(out.strip())
            (bin_ / "pid").write_text(out)
        return {"id": f"{key}-id", "sessionId": f"{key}-session", "name": f"software-factory {key}",
                "kind": "background", "cwd": str(clone), "state": state, **more}

    def wrote(key, uuid, text, **more):
        said = {"type": "assistant", "uuid": uuid, "timestamp": "2026-12-17T10:00:00.000Z",
                "message": {"content": [{"type": "text", "text": text}]}, **more}
        with open(log / f"{key}-session.jsonl", "a") as f:
            f.write(json.dumps(said) + "\n")

    def run(*args):
        capsys.readouterr()
        try:
            workers.main(list(map(str, args)))
        except ship.Fail as e:
            return 1, str(e)
        return 0, capsys.readouterr().out.rstrip("\n")

    def ran(verb):
        log = bin_ / "ran.jsonl"
        every = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return next((call for call in reversed(every) if call[1] == verb), None)

    brief = world.tmp / "brief.md"
    brief.write_text(BRIEF.format(clone))
    rows()
    yield SimpleNamespace(rows=rows, row=row, wrote=wrote, run=run, ran=ran, brief=brief, clone=clone, log=log,
                          bin=bin_, due=workers.due, world=world, parts=on)
    for pid in started:
        subprocess.run(["kill", pid], capture_output=True)


NOTICE = ('now ask to be told when its turn ends: '
          'SendMessage({to: "software-factory EX-12", message: "", notify_when_idle: true})')


def test_other_sessions_are_no_workers(desk):
    desk.rows(desk.row(name="my own session"), desk.row(name=None), desk.row(kind="interactive"),
              desk.row(name="factory EX-12"))   # another plugin's worker
    assert desk.run("ls") == (0, "no workers")


@pytest.mark.parametrize("name", ["pr-flow", "switchboard"])
def test_no_worker_starts_that_would_miss_a_command_of_its_first_steps(desk, name):
    """It claims its work with switchboard and makes its folder with pr-flow: else a session ends at its first step."""
    (desk.bin / name).unlink()
    code, said = desk.run("start", "EX-12", "Say hello", desk.brief)
    assert code == 1 and said.startswith("no worker starts: ") and f"/plugin install {name}@" in said
    assert desk.ran("--bg") is None


def test_a_worker_starts_in_the_clone_and_is_told_who_writes_what_to_read_and_its_claim(desk):
    code, said = desk.run("start", "EX-12", 'Say "hello"  to `mona` $(y)', desk.brief)
    assert (code, said) == (0, f"worker EX-12 started: claude attach new1\n{NOTICE}")
    cwd, *args = desk.ran("--bg")
    assert Path(cwd) == desk.clone.resolve()
    assert args[:6] == ["--bg", "--name", "software-factory EX-12", "--model", "opus", "--settings"]
    lead, first, brief = args[7].split("\n\n")
    assert lead.startswith('Factory worker EX-12: Say "hello" to `mona` $(y)\n') and "not the user" in lead
    for step in ("build", "open", "check"):
        assert f"\nsoftware-factory words {step} --repo octocat/hello --item EX-12\n" in first
    claim = first.rpartition("Your claim: ")[2]
    shell = f'switchboard() {{ printf "%s\\n" "$@"; }}; {claim}'
    given = subprocess.run(["sh", "-c", shell], capture_output=True, text=True)
    assert given.stdout.splitlines() == ["lease", "ticket:EX-12", "acquire", "--ttl", "72h", "--purpose",
                                         'factory: 3 build · Say "hello" to `mona` $(y)']
    assert brief == desk.brief.read_text()


def test_one_that_only_studies_its_work_reads_the_step_groom_and_gives_its_claim_back(desk):
    code, said = desk.run("start", "EX-12", "Say hello", desk.brief, "--groom")
    assert (code, said) == (0, f"worker EX-12 started: claude attach new1\n{NOTICE}")
    first = desk.ran("--bg")[8].split("\n\n")[1].splitlines()
    assert "switchboard lease ticket:EX-12 acquire --ttl 72h --purpose 'factory: 1 groom · Say hello'" in first
    assert [line for line in first if line.startswith("software-factory")] == [
        "software-factory words groom --repo octocat/hello --item EX-12"]
    assert first[-2:] == ['switchboard doing ""', "switchboard lease ticket:EX-12 release "
                          "--result 'pass: the brief is done' --state 'NOT checked'"]


@pytest.mark.parametrize("groom", [(), ("--groom",)])
def test_the_effort_that_the_user_named_goes_to_claude_code(desk, groom):
    assert desk.run("start", "EX-12", "Say hello", desk.brief, "--effort", "xhigh", *groom)[0] == 0
    args = desk.ran("--bg")
    assert args[args.index("--effort") + 1] == "xhigh"


def test_a_worker_without_one_has_the_effort_of_the_users_settings(desk):
    desk.run("start", "EX-12", "Say hello", desk.brief)
    assert "--effort" not in desk.ran("--bg")


def test_no_worker_starts_with_an_effort_that_claude_code_would_ignore(desk, capsys):
    """It only warns about one it doesn't know, and the worker would run with the usual one."""
    with pytest.raises(SystemExit):
        desk.run("start", "EX-12", "Say hello", desk.brief, "--effort", "hihg")
    assert "xhigh" in capsys.readouterr().err and not desk.ran("--bg")


@pytest.mark.parametrize("draft, stage", [(True, "3 build"), (False, "5 finish")])
def test_work_on_a_pull_request_out_of_draft_is_no_build(desk, draft, stage):
    """A target counts the builds that run: a conflict on a finished one takes no place of theirs."""
    open_pulls(desk, draft, hello_8=["EX-12"])
    assert desk.run("start", "hello#8", "Say hello", desk.brief)[0] == 0
    assert f"--purpose 'factory: {stage} · Say hello'" in desk.ran("--bg")[8]


def test_its_settings_hold_the_guard_and_no_second_worktree(desk):
    desk.run("start", "EX-12", "Say hello", desk.brief)
    its = json.loads(desk.ran("--bg")[7])
    assert its["worktree"] == {"bgIsolation": "none"}
    (group,), = its["hooks"].values()
    assert group["matcher"] == "^(Bash|Monitor|PowerShell|RemoteTrigger)$|mcp__claude_ai_Example__"
    (hook,) = group["hooks"]
    assert (hook["command"], hook["onFailure"]) == ("python3", "block")
    # The plugin's folder goes away after an update: the guard is a copy in the state folder.
    assert Path(hook["args"][0]).parent == desk.world.state and Path(hook["args"][0]).read_text() == GUARD.read_text()
    example = "mcp__claude_ai_Example__"
    for tool, command, code in (("Bash", "gh pr merge 7", 2), ("Bash", "gh pr view 7", 0),
                                (example + "CreateIssue", "", 2), (example + "GetIssue", "", 0)):
        event = json.dumps({"tool_name": tool, "tool_input": {"command": command}, "cwd": str(desk.clone)})
        p = subprocess.run([sys.executable, *hook["args"]], input=event, text=True, capture_output=True)
        assert p.returncode == code, (tool, command)


def test_without_a_part_that_reads_a_connector_the_guard_sees_shell_commands_only(desk):
    desk.parts.clear()
    desk.run("start", "EX-12", "Say hello", desk.brief)
    hook, = json.loads(desk.ran("--bg")[7])["hooks"]["PreToolUse"]
    assert hook["matcher"] == "^(Bash|Monitor|PowerShell|RemoteTrigger)$"


def test_nobody_starts_while_a_mistake_may_hide_which_connectors_are_read(desk):
    desk.world.settings(user='version = 1\n[on]\nparts = "my-list"\n')
    code, said = desk.run("start", "EX-12", "Say hello", desk.brief)
    assert code == 1 and "no worker starts while a mistake in your settings" in said and not desk.ran("--bg")


def test_a_key_is_quoted_in_the_first_commands(desk):
    desk.run("start", "EX-1;ls", "Say hello", desk.brief)
    assert "words build --repo octocat/hello --item 'EX-1;ls'\n" in desk.ran("--bg")[8]


@pytest.mark.parametrize("key, listed, claim, about", [
    ("hello#7", [], "'pr:hello#7'", "--pr https://github.com/octocat/hello/pull/7"),
    ("octocat/hello#7", [], "'pr:octocat/hello#7'", "--pr https://github.com/octocat/hello/pull/7"),
    ("octocat/hello#12", ["octocat/hello#12"], "'ticket:octocat/hello#12'", "--item 'octocat/hello#12'"),
    ("hello#12", ["octocat/hello#12"], "'ticket:octocat/hello#12'", "--item 'octocat/hello#12'"),
    ("EX-41b", ["hello#EX-41b"], "'ticket:hello#EX-41b'", "--item 'hello#EX-41b'"),
    ("dark-mode", [], "ticket:dark-mode", "--item dark-mode"),
])
def test_an_item_a_pull_request_and_an_ask_have_each_their_claim_and_words(desk, load, key, listed, claim, about):
    desk.world.state.mkdir(exist_ok=True)
    (desk.world.state / "items.json").write_text(json.dumps(
        {**load("items").BEFORE, "tickets": dict.fromkeys(listed, {"part": "linear"})}))
    assert desk.run("start", key, "Say hello", desk.brief)[0] == 0
    prompt = desk.ran("--bg")[8]
    assert f"lease {claim} acquire" in prompt and f"words build --repo octocat/hello {about}\n" in prompt


@pytest.mark.parametrize("brief, why", [
    ("Repo: octocat/hello, clone: /\n", "starts with `Work:"),
    ("Work: Say hello.\n", "`Repo: <owner/repo>, clone: <its folder>`"),
    ("Work: Say hello.\nRepo: octocat/hello, clone: ~/nowhere\n", "nowhere is no folder"),
])
def test_a_brief_without_its_work_or_its_folder_starts_nobody(desk, brief, why):
    desk.brief.write_text(brief)
    code, said = desk.run("start", "EX-12", "Say hello", desk.brief)
    assert code == 1 and why in said and not desk.ran("--bg")


def test_no_second_worker_on_the_same_work(desk):
    desk.rows(desk.row())
    code, said = desk.run("start", "EX-12", "Say hello", desk.brief)
    assert code == 1 and "EX-12 has a worker already, EX-12 (EX-12-id returned)" in said and not desk.ran("--bg")


@pytest.mark.parametrize("key", ["hello#8", "octocat/hello#8"])
@pytest.mark.parametrize("worker, branch", [("dark-mode", "feat/dark-mode"), ("fix-login", "fix/login"),
                                            ("EX-12", "x"), ("hello#8", "x"), ("octocat/hello#8", "x")])
def test_the_worker_of_an_item_or_an_ask_is_the_one_of_its_pull_request_too(desk, key, worker, branch):
    desk.world.state.mkdir(exist_ok=True)
    (desk.world.state / "watch-state.json").write_text(json.dumps({"hello#8": {
        "url": "https://github.com/octocat/hello/pull/8", "tickets": ["EX-12"], "branch": branch}}))
    desk.rows(desk.row(worker), desk.row("mode"), desk.row("mona/hello#8"), desk.row("hello#18"))
    code, said = desk.run("start", key, "Dark mode", desk.brief)
    assert code == 1 and f"{key} has a worker already, {worker} ({worker}-id returned)" in said
    assert desk.run("tell", key, desk.brief)[1].startswith(f"worker {worker} goes on: ")


PULLS = {"hello#8": {"url": "https://github.com/octocat/hello/pull/8", "tickets": ["EX-12"], "branch": "x",
                     "draft": True}}


def open_pulls(desk, draft=True, **rows):
    """open_pulls(desk, hello_8=["EX-12"]): the watcher has hello#8, of EX-12. A branch in place of items: of none."""
    desk.world.state.mkdir(exist_ok=True)
    (desk.world.state / "watch-state.json").write_text(json.dumps({name.replace("_", "#"): {
        "url": f"https://github.com/octocat/hello/pull/{name[6:]}", "tickets": its if isinstance(its, list) else [],
        "branch": "x" if isinstance(its, list) else its, "draft": draft} for name, its in rows.items()}))


def test_all_pull_requests_of_an_item_have_one_worker(desk):
    open_pulls(desk, hello_8=["EX-12"], hello_9=["EX-12"])
    desk.rows(desk.row("hello#8"))
    code, said = desk.run("start", "hello#9", "Say hello", desk.brief)
    assert code == 1 and "hello#9 has a worker already, hello#8" in said and not desk.ran("--bg")


def test_a_worker_of_an_item_has_its_name_and_goes_on_after_a_merge(desk):
    open_pulls(desk, hello_8=["EX-12"], hello_9=["EX-12"])
    code, said = desk.run("start", "hello#8", "Say hello", desk.brief)
    assert code == 0 and said.startswith("worker EX-12 started") and "lease ticket:EX-12 acquire" in desk.ran("--bg")[8]
    open_pulls(desk, hello_9=["EX-12"])
    desk.rows(desk.row("EX-12"))
    assert desk.run("tell", "hello#9", desk.brief)[0] == 0


def test_a_worker_is_found_by_any_item_of_its_pull_request(desk):
    open_pulls(desk, hello_8=["EX-12", "EX-13"])
    desk.rows(desk.row("EX-13"))
    assert desk.run("start", "hello#8", "Say hello", desk.brief)[0] == 1
    assert desk.run("tell", "hello#8", desk.brief)[0] == 0


def test_an_ask_with_an_open_pull_request_goes_on_under_the_name_of_that_one(desk):
    open_pulls(desk, hello_8="feat/dark-mode")
    code, said = desk.run("start", "dark-mode", "Dark mode", desk.brief)
    assert code == 1 and "dark-mode has an open pull request: hello#8." in said and not desk.ran("--bg")


@pytest.mark.parametrize("file, holds", [("watch-state.json", PULLS), ("watch-state-reported.json", {"prs": PULLS})])
def test_an_item_with_an_open_pull_request_goes_on_under_the_name_of_that_one(desk, file, holds):
    """Also one that the last look missed: it is still among those that the watcher told of."""
    desk.world.state.mkdir(exist_ok=True)
    (desk.world.state / file).write_text(json.dumps(holds))
    code, said = desk.run("start", "EX-12", "Say hello", desk.brief)
    assert code == 1 and "EX-12 has an open pull request: hello#8." in said and not desk.ran("--bg")
    assert desk.run("start", "hello#8", "Say hello", desk.brief)[0] == 0


@pytest.mark.parametrize("key", ["hello#8", "octocat/hello#8"])
def test_the_worker_of_a_pull_request_with_an_item_claims_the_item(desk, key):
    desk.world.state.mkdir(exist_ok=True)
    (desk.world.state / "watch-state.json").write_text(json.dumps(PULLS))
    assert desk.run("start", key, "Say hello", desk.brief)[0] == 0
    prompt = desk.ran("--bg")[8]
    assert "lease ticket:EX-12 acquire" in prompt and "--pr https://github.com/octocat/hello/pull/8\n" in prompt


def test_a_pull_request_with_a_worker_of_its_own_and_one_on_its_item_means_its_own(desk):
    desk.world.state.mkdir(exist_ok=True)
    (desk.world.state / "watch-state.json").write_text(json.dumps(PULLS))
    desk.rows(desk.row("EX-12"), desk.row("hello#8"))
    assert desk.run("tell", "hello#8", desk.brief)[1].startswith("worker hello#8 goes on: ")


def test_a_brief_about_another_repo_of_the_same_name_is_refused(desk):
    desk.world.state.mkdir(exist_ok=True)
    pull = {"branch": "feat/x", "url": "https://github.com/example/hello/pull/9", "tickets": []}
    (desk.world.state / "watch-state.json").write_text(json.dumps({"hello#9": pull}))
    code, said = desk.run("start", "hello#9", "Say hello", desk.brief)
    assert code == 1 and "example/hello/pull/9" in said and "names octocat/hello" in said and not desk.ran("--bg")


@pytest.mark.parametrize("key", ["dark mode", "EX-12 again", ""])
def test_a_key_by_which_nobody_would_find_the_worker_again_is_refused(desk, key):
    code, said = desk.run("start", key, "Dark mode", desk.brief)
    assert code == 1 and "such as dark-mode" in said and not desk.ran("--bg")


def test_tell_waits_for_the_process_to_end_so_that_no_copy_starts(desk):
    desk.rows(desk.row(pid=True, status="idle"))
    assert desk.run("tell", "EX-12", desk.brief) == (0, f"worker EX-12 goes on: claude attach EX-12-id\n{NOTICE}")
    cwd, *args = desk.ran("--resume")
    # No option beside these two: with one, Claude Code starts a copy, and the copy has no guard.
    assert Path(cwd) == desk.clone.resolve() and args[:3] == ["--resume", "EX-12-session", "--bg"] and len(args) == 4
    assert args[3].startswith("Factory worker EX-12: next turn\n") and args[3].endswith(BRIEF.format(desk.clone))


def test_a_copy_that_starts_all_the_same_is_taken_away_and_said(desk):
    desk.rows(desk.row())
    (desk.bin / "copies").touch()
    code, said = desk.run("tell", "EX-12", desk.brief)
    assert code == 1 and "started a copy (copy1)" in said and desk.ran("stop")[2] == "copy1"
    assert desk.run("ls") == (0, "EX-12 returned · claude attach EX-12-id")


@pytest.mark.parametrize("more, state", [
    ({"state": "working", "status": "busy"}, "working"),
    ({"state": "done", "status": "busy"}, "working"),   # its turn has ended, a command that it started runs on
    ({"state": "blocked", "status": "waiting", "waitingFor": "permission prompt"}, "waits (permission prompt)"),
])
@pytest.mark.parametrize("verb", ["tell", "rm"])
def test_one_in_the_middle_of_a_turn_or_at_a_dialog_is_left_alone(desk, more, state, verb):
    desk.rows(desk.row(pid=1, **more))
    code, said = desk.run(verb, "EX-12", *([desk.brief] if verb == "tell" else []))
    assert code == 1 and f"EX-12 {state}: wait for it" in said and "claude attach EX-12-id" in said
    assert not desk.ran("stop")


def test_an_idle_process_has_returned_whatever_its_state_says(desk):
    """Seen on Claude Code 2.1.358: a finished turn that stays `working`."""
    desk.wrote("EX-12", "a1", "It is pushed")
    desk.rows(desk.row(state="working", status="busy", pid=1))
    assert desk.run("ls")[1].startswith("EX-12 working · ") and desk.due() == {}
    desk.rows(desk.row(state="working", status="idle", pid=True))
    assert desk.run("ls")[1].startswith("EX-12 returned · ")
    assert desk.due() == {"EX-12-id returned a1": "worker EX-12 returned: read `software-factory report EX-12`"}
    assert desk.run("report", "EX-12") == (0, "It is pushed")
    assert desk.due() == {"EX-12-id returned a1": ""}
    assert desk.run("tell", "EX-12", desk.brief)[0] == 0
    desk.rows(desk.row(state="working", status="idle", pid=True))
    assert desk.run("rm", "EX-12") == (0, "removed EX-12-id")


def test_of_two_workers_with_one_name_none_is_told(desk):
    desk.rows(desk.row(), desk.row(id="other"))
    code, said = desk.run("tell", "EX-12", desk.brief)
    assert code == 1 and said.startswith("EX-12 has 2 workers; EX-12-id returned; other returned. Keep one: claude rm ")


def test_the_watcher_gets_one_line_for_each_worker_to_look_at(desk):
    desk.rows(desk.row("EX-1", "working"), desk.row("EX-2"),
              desk.row("EX-3", "blocked", waitingFor="permission prompt"), desk.row("EX-4", "failed", status="idle"),
              desk.row("EX-5", "blocked"), desk.row("EX-6", "stopped"))
    desk.wrote("EX-2", "u1", "It is pushed")
    desk.wrote("EX-2", "u2", "")
    with open(desk.log / "EX-2-session.jsonl", "a") as f:
        f.write('{"type": "user", "uuid": "u3", "mess\n')   # one that is being written
    assert desk.due() == {
        "EX-2-id returned u2": "worker EX-2 returned: read `software-factory report EX-2`",
        "EX-3-id waits (permission prompt) ":
            "worker EX-3 waits (permission prompt): only the user can answer it: claude attach EX-3-id",
        "EX-4-id failed ": "worker EX-4 failed: `software-factory tell EX-4` it to go on",
        "EX-5-id returned ": "worker EX-5 returned: read `software-factory report EX-5`",
        "EX-6-id stopped ": "worker EX-6 stopped: perhaps the user did that: ask them before `software-factory tell "
                            "EX-6` it to go on, unless they have just ended `pause all`"}


def test_a_report_silences_its_turn_and_no_other(desk):
    desk.rows(desk.row(), desk.row("EX-4", "failed"))
    desk.wrote("EX-12", "u1", "It is pushed")
    desk.wrote("EX-12", "u2", "")
    assert desk.run("report", "EX-12") == (0, "It is pushed")   # the newest message holds no text
    assert desk.due()["EX-12-id returned u2"] == "" and desk.due()["EX-4-id failed "].startswith("worker EX-4 failed")
    desk.wrote("EX-12", "u3", "The second one\nQuestion: A or B?")
    assert desk.due()["EX-12-id returned u3"].startswith("worker EX-12 returned")
    assert desk.run("report", "EX-12") == (0, "The second one\nQuestion: A or B?")


def test_a_command_that_ends_after_the_report_does_not_hide_it(desk):
    """Seen on 2.1.358: what ran in the background starts one more turn. The answer to an earlier prompt is no part."""
    desk.rows(desk.row())
    for uuid, text, by in (("p1", "The brief", "human"), ("a1", "The first report", None), ("p2", "Go on", "human"),
                           ("a2", "I look at it", None), ("a3", "It is pushed", None),
                           ("p3", "`sleep` has ended", "task-notification"), ("a4", "Nothing to do", None)):
        desk.wrote("EX-12", uuid, text, **({"type": "user", "origin": {"kind": by}} if by else {}))
    assert desk.run("report", "EX-12") == (0, "It is pushed\n\nNothing to do")


def test_a_stop_hook_after_the_report_does_not_hide_it(desk):
    """Such a message has no `origin`."""
    desk.rows(desk.row())
    desk.wrote("EX-12", "a1", "It is pushed. Question: A or B?")
    desk.wrote("EX-12", "h1", "", type="user", isMeta=True, message={"content": "Stop hook feedback: save it"})
    desk.wrote("EX-12", "a2", "Saved nothing.")
    assert desk.run("report", "EX-12") == (0, "It is pushed. Question: A or B?\n\nSaved nothing.")


def test_a_second_dialog_is_news_and_no_report_silences_one(desk):
    desk.rows(desk.row(state="blocked", waitingFor="permission prompt"))
    for turn in ("d1", "d2"):
        desk.wrote("EX-12", turn, "")
        desk.run("report", "EX-12")
        assert desk.due()[f"EX-12-id waits (permission prompt) {turn}"].startswith("worker EX-12 waits")


def test_one_that_a_usage_limit_stops_is_noted_for_the_sidebar_until_that_is_over(desk, load):
    def noted(over):
        desk.wrote("EX-12", "u1", "Limit", isApiErrorMessage=True, quotaLimits={"resetsAt": over})
        desk.due()
        return load("store").load(load("store").STOPPED())
    desk.rows(desk.row())
    over = time.time() + 600
    assert noted(over) == {"EX-12": over} and noted(time.time() - 1) == {}


def test_a_turn_that_a_usage_limit_broke_off_has_stopped_and_is_due_when_the_limit_is_over(desk):
    limit = "You've hit your 5-hour limit · resets 8pm"
    desk.rows(desk.row())
    desk.wrote("EX-12", "u1", "Half of it is done")
    broke_off = {"isApiErrorMessage": True, "error": "rate_limit"}
    over = time.time() + 600
    desk.wrote("EX-12", "u2", limit, **broke_off, quotaLimits={"resetsAt": over})
    assert desk.run("ls") == (0, f"EX-12 stopped ({limit}) · claude attach EX-12-id")
    assert desk.due() == {f"EX-12-id stopped ({limit}) u2 until": f"worker EX-12 stopped until "
                          f"{datetime.fromtimestamp(over):%m-%d %H:%M} ({limit}): nothing to do before that"}
    desk.wrote("EX-12", "u3", limit, **broke_off, quotaLimits={"resetsAt": time.time() - 1})
    assert desk.due() == {f"EX-12-id stopped ({limit}) u3":
                          f"worker EX-12 stopped ({limit}): `software-factory tell EX-12` it to go on"}
    desk.wrote("EX-12", "n1", "<task-notification>", type="user")   # a command of its own ended, and no turn came of it
    assert [*desk.due()] == [f"EX-12-id stopped ({limit}) n1"]
    assert desk.run("tell", "EX-12", desk.brief)[0] == 0
    desk.wrote("EX-12", "u4", "Overloaded", isApiErrorMessage=True, error="server_error")   # nothing to wait for
    assert [*desk.due()] == ["EX-12-id stopped (Overloaded) u4"]
    desk.wrote("EX-12", "u5", "")   # it went on, with a call that says nothing
    assert [*desk.due()] == ["EX-12-id returned u5"]


# ---- all of them, for `software-factory pause all`

@pytest.fixture
def leaves(desk):
    """`leaves("cd here && sleep 300")`: runs this, and gives the id of a process that it leaves behind. Nobody here is
    its parent, so once it has ended it is gone. What still runs in the end is ended."""
    left = []

    def run(command, session="EX-12-session"):
        """`command` starts one in the background, as a command of this session."""
        its = subprocess.run(["sh", "-c", f"{command} >/dev/null 2>&1 & echo $!"], capture_output=True, text=True,
                             env={**os.environ, "CLAUDE_CODE_SESSION_ID": session})
        left.append(int(its.stdout))
        return left[-1]
    yield run
    for pid in left:   # by force, because one of them doesn't listen
        subprocess.run(["kill", "-9", str(pid)], capture_output=True)


@pytest.fixture
def stop_all(desk, load):
    """What it says; whether all went well."""
    return lambda: [*map(tuple, load("workers").stop_all())]


def child(pid):
    """The process that this one has started, once it has."""
    while not (found := subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()):
        time.sleep(0.02)
    return int(found[0])


def runs(pid):
    """A process that has ended stays listed, as Z, until it is cleared away. `kill -0` still finds it."""
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
    return state[:1] not in ("", "Z")


def test_a_worker_in_the_middle_of_its_work_is_stopped_with_what_it_left_running(desk, leaves, stop_all):
    """`claude stop` ends the worker's own process only: the `sleep` that this one started runs on."""
    its = leaves("sh -c 'sleep 301 & wait'")
    command = child(its)
    desk.rows({**desk.row(state="working", status="busy"), "pid": its})
    assert stop_all() == [(True, "stopped: worker EX-12, and what it left running: sleep 301")]
    assert not runs(its) and not runs(command)
    assert desk.ran("stop")[1:] == ["stop", "EX-12-id"] and desk.ran("rm") is None
    assert ["perhaps the user did that: ask them" in line for line in desk.due().values()] == [True]


def test_a_shell_is_no_name_for_what_it_runs(desk, leaves, stop_all):
    its = leaves("sh -c '/bin/bash -c \"sleep 306; true\" & wait'")
    child(child(its))
    desk.rows({**desk.row(state="working", status="busy"), "pid": its})
    assert stop_all() == [(True, "stopped: worker EX-12, and what it left running: sleep 306")]


@pytest.fixture
def tree(desk):
    """`tree("fix/greeting", "Ticket: EX-12")`: a worktree on this branch, with this as the first line of its spec."""
    git = ["git", "-C", desk.clone, "-c", "user.name=mona", "-c", "user.email=mona@example.com"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)

    def make(branch, spec=""):
        folder = desk.world.tmp / "hello.worktrees" / branch.replace("/", "-")
        subprocess.run([*git, "worktree", "add", "-q", "-b", branch, folder], check=True, capture_output=True)
        if spec:
            (folder / ".local-dev" / "ship").mkdir(parents=True)
            (folder / ".local-dev" / "ship" / "spec.md").write_text(f"{spec}\n\n## Acceptance criteria\n")
        return folder
    return make


@pytest.mark.parametrize("key, branch, spec", [
    ("EX-12", "fix/greeting", "Ticket: EX-12"), ("dark-mode", "feat/dark-mode", "Ask: make it dark"),
    ("hello#7", "fix/typo", "")], ids=["an item", "an ask", "a pull request"])
def test_what_was_cut_loose_in_the_worktree_of_its_own_work_is_ended(desk, leaves, tree, stop_all, load, key, branch,
                                                                     spec):
    load("store").save(load("store").WATCH(), {"hello#7": {**PULL, "branch": "fix/typo"}})
    own = tree(branch, spec)
    desk.wrote(key, "a", "Here now.", cwd=str(own))
    loose = leaves(f"cd '{own}' && exec sleep 302", f"{key}-session")
    desk.rows(desk.row(key, state="working", status="busy", pid=True))
    assert stop_all() == [(True, f"stopped: worker {key}, and what it left running: sleep 302")]
    assert not runs(loose)


def test_a_command_in_the_clone_or_with_a_living_parent_is_not_the_workers(desk, leaves, tree, stop_all):
    own = tree("fix/greeting", "Ticket: EX-12")
    desk.wrote("EX-12", "a", "Off I go.", cwd=str(desk.clone))
    desk.wrote("EX-12", "b", "Here now.", cwd=str(own))
    in_clone, users = leaves(f"cd '{desk.clone}' && exec sleep 303"), subprocess.Popen(["sleep", "304"], cwd=own)
    desk.rows(desk.row(state="working", status="busy", pid=True))
    try:
        assert stop_all() == [(True, "stopped: worker EX-12")]
        assert runs(in_clone) and users.poll() is None
    finally:
        users.kill()
        users.wait()


MAYBE = "stopped: worker EX-12; still running, because it may be somebody else's: "


def test_one_in_a_worktree_that_it_only_looked_into_stays_and_is_named(desk, leaves, tree, stop_all):
    """Another session works on EX-13 there, and this worker did `cd ../ex-13 && git log`."""
    theirs = tree("feat/ex-13", "Ticket: EX-13")
    desk.wrote("EX-12", "a", "Looked at how EX-13 does it.", cwd=str(theirs))
    server = leaves(f"cd '{theirs}' && exec sleep 307")
    desk.rows(desk.row(state="working", status="busy", pid=True))
    assert stop_all() == [(True, f"{MAYBE}{server} sleep 307")]
    assert runs(server)


def test_what_the_worker_runs_itself_ends_wherever_it_works(desk, leaves, tree, stop_all):
    theirs = tree("feat/ex-13", "Ticket: EX-13")
    desk.wrote("EX-12", "a", "Looked at how EX-13 does it.", cwd=str(theirs))
    its = leaves(f"cd '{theirs}' && exec sh -c 'sleep 311 & wait'")
    command = child(its)
    desk.rows({**desk.row(state="working", status="busy"), "pid": its})
    assert stop_all() == [(True, "stopped: worker EX-12, and what it left running: sleep 311")]
    assert not runs(command)


def test_one_with_a_terminal_in_it_such_as_the_users_tmux_stays(desk, leaves, tree, stop_all):
    own = tree("fix/greeting", "Ticket: EX-12")
    desk.wrote("EX-12", "a", "Here now.", cwd=str(own))
    (desk.world.tmp / "mux").write_text("import pty; pty.spawn(['sleep', '308'])")
    server = leaves(f"cd '{own}' && exec {sys.executable} ../../mux")
    pane = child(server)
    desk.rows(desk.row(state="working", status="busy", pid=True))
    [(well, said)] = stop_all()
    assert well and said.startswith(f"{MAYBE}{server} ") and runs(server) and runs(pane)


def test_one_that_is_older_than_the_worker_stays(desk, leaves, tree, stop_all):
    own = tree("fix/greeting", "Ticket: EX-12")
    older = leaves(f"cd '{own}' && exec sleep 309")
    desk.wrote("EX-12", "a", "Here now.", cwd=str(own), timestamp="2999-01-01T00:00:00.000Z")
    desk.rows(desk.row(state="working", status="busy", pid=True))
    assert stop_all() == [(True, f"{MAYBE}{older} sleep 309")]
    assert runs(older)


ON_LINUX = pytest.mark.skipif(not Path("/proc/self/environ").exists(), reason="only Linux shows it")


@ON_LINUX
def test_an_editor_that_the_user_opened_there_stays(desk, leaves, tree, stop_all):
    """`code .` in the worktree: on Linux its command says nothing about an app."""
    own = tree("fix/greeting", "Ticket: EX-12")
    desk.wrote("EX-12", "a", "Here now.", cwd=str(own))
    editor = leaves(f"cd '{own}' && exec sleep 312", "")
    desk.rows(desk.row(state="working", status="busy", pid=True))
    assert stop_all() == [(True, f"{MAYBE}{editor} sleep 312")]
    assert runs(editor)


@pytest.mark.parametrize("more", ["", " --deserialize=22"], ids=["as it began", "after its update"])
def test_on_a_linux_desktop_the_users_systemd_is_the_parent_of_what_was_cut_loose(desk, leaves, tree, load, more):
    own, workers, every = tree("fix/greeting", "Ticket: EX-12"), load("workers"), load("tools").processes
    desk.wrote("EX-12", "a", "Here now.", cwd=str(own))
    loose = leaves(f"cd '{own}' && exec sleep 310")
    now = every()
    now |= {loose: {**now[loose], "parent": 900}, 900: {**now[1], "command": f"/usr/lib/systemd/systemd --user{more}"}}
    desk.rows(desk.row())
    assert workers.detached(*workers.workers(), now) == ({loose}, set())


def test_an_app_that_has_the_worktree_open_stays(desk, leaves, tree, stop_all):
    own, app = tree("fix/greeting", "Ticket: EX-12"), desk.world.tmp / "Editor.app" / "Contents" / "editor"
    app.parent.mkdir(parents=True)
    app.write_text("while :; do sleep 0.1; done\n")
    desk.wrote("EX-12", "a", "Here now.", cwd=str(own))
    editor = leaves(f"cd '{own}' && exec sh '{app}'")
    desk.rows(desk.row(state="working", status="busy", pid=True))
    assert stop_all() == [(True, "stopped: worker EX-12")]
    assert runs(editor)


def test_said_inside_a_worker_it_does_not_end_itself(desk, leaves):
    """The user has opened the worker with `claude attach`, and runs the command there."""
    go, out = desk.world.tmp / "go", desk.world.tmp / "said"
    its = leaves(f"sh -c 'until [ -e {go} ]; do sleep 0.05; done; "
                 f"{sys.executable} {PAUSE} pause all >{out}; sleep 305'")
    desk.rows({**desk.row(state="working", status="busy"), "pid": its})
    go.touch()
    ends = time.monotonic() + 20
    while "stopped: worker EX-12" not in (out.read_text() if out.exists() else ""):
        assert time.monotonic() < ends
        time.sleep(0.1)


def test_one_that_does_not_go_when_it_is_asked_to_is_ended_by_force(desk, leaves, load, monkeypatch):
    workers = load("workers")
    monkeypatch.setattr(workers, "ended", lambda pids, seconds, really=workers.ended: really(pids, 0.5))
    deaf = leaves("sh -c 'trap \"\" TERM; while :; do sleep 0.1; done'")
    child(deaf)
    assert workers.end([deaf]) and not runs(deaf)


@pytest.mark.parametrize("more, stopped", [
    ({"state": "working", "status": "busy"}, True),
    ({"state": "blocked", "status": "waiting", "waitingFor": "permission prompt"}, True),
    ({"state": "done", "status": "shell"}, True),             # its turn is over, and a command of its runs
    ({"state": "done", "status": "idle"}, False),
    ({"state": "done"}, False)], ids=str)
def test_only_one_that_does_something_is_stopped(desk, stop_all, more, stopped):
    desk.rows(desk.row(**more, **({"pid": True} if "status" in more else {})))
    assert stop_all() == ([(True, "stopped: worker EX-12")] if stopped else [])
    assert bool(desk.ran("stop")) == stopped


def test_one_that_can_not_be_stopped_is_named(desk, stop_all):
    desk.rows(desk.row(state="working", status="busy", pid=True))
    (desk.bin / "stuck").touch()
    assert stop_all() == [(False, 'NOT stopped: worker EX-12: `claude stop` says "no answer"')]


def test_while_everything_is_paused_nobody_starts_and_nobody_goes_on(desk, load):
    desk.rows(desk.row())
    load("store").save(load("store").PAUSE_ALL(), {"set": 0})
    told = [desk.run("start", "EX-13", "Sing", desk.brief), desk.run("tell", "EX-12", desk.brief)]
    assert [(code, said[:27]) for code, said in told] == [(1, "nothing starts or lands now")] * 2
    assert desk.ran("--bg") is None and desk.ran("--resume") is None


@pytest.mark.parametrize("how, key", [("tell", "EX-12"), ("tell", "hello#7"), ("tell", "dark-mode"),
                                      ("start", "hello#7")])
def test_a_new_instruction_ends_that_its_pull_request_is_finished(desk, load, how, key):
    store, hello = load("store"), "https://github.com/octocat/hello/pull"
    store.save(store.WATCH(), {"hello#7": {"url": f"{hello}/7", "branch": "feat/dark-mode", "tickets": ["EX-12"],
                                           "draft": True},
                               "hello#8": {"url": f"{hello}/8", "branch": "feat/more", "tickets": ["EX-13"],
                                           "draft": True}})
    store.save(store.PACKETS(), {f"{hello}/7": "a7", f"{hello}/8": "a8"})
    desk.rows(*([desk.row(key)] if how == "tell" else []))
    assert desk.run(how, key, *(["Say more"] if how == "start" else []), desk.brief)[0] == 0
    assert store.load(store.PACKETS()) == {f"{hello}/8": "a8"}


def test_a_study_of_a_finished_pull_request_leaves_it_finished(desk, load):
    store = load("store")
    open_pulls(desk, hello_7=["EX-12"])
    store.save(store.PACKETS(), {"https://github.com/octocat/hello/pull/7": "a7"})
    assert desk.run("start", "hello#7", "Look again", desk.brief, "--groom")[0] == 0
    assert store.load(store.PACKETS()) == {"https://github.com/octocat/hello/pull/7": "a7"}


def test_rm_takes_it_off_the_list(desk):
    desk.rows(desk.row())
    assert desk.run("rm", "EX-12") == (0, "removed EX-12-id")
    assert desk.run("ls") == (0, "no workers")
    assert desk.run("report", "EX-12") == (1, "EX-12 has 0 workers")


def test_a_brief_that_cannot_be_read_is_named(desk, capsys):
    with pytest.raises(SystemExit):
        desk.run("start", "EX-12", "Say hello", desk.world.tmp / "gone.md")
    assert "gone.md can't be read" in capsys.readouterr().err and not desk.ran("--bg")


def test_what_claude_says_when_it_fails_is_said(desk, monkeypatch):
    (desk.bin / "odd").touch()
    assert desk.run("start", "EX-12", "Say hello", desk.brief) == (1, "no session id in: hm")
    (desk.bin / "down").touch()
    assert desk.run("ls") == (1, '`claude agents` says "no daemon is there"')
    monkeypatch.setenv("PATH", "/nowhere")
    code, said = desk.run("ls")
    assert code == 1 and "`claude agents` does not start" in said
