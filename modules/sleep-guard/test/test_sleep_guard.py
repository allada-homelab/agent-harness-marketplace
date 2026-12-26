import json
import os
import subprocess
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1]
[ENTRY] = json.loads((MODULE / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"]
SESSION_VARS = {"pi": "PI_SESSION_ID", "dsh": "DSH_SESSION_ID"}


def fire(stdin, **env):
    """Start the hook the way a harness does: with the command and the timeout in hooks.json."""
    hook = ENTRY["hooks"][0]
    env = {**{k: v for k, v in os.environ.items() if k not in SESSION_VARS.values()}, **env}
    return subprocess.run(hook["command"], shell=True, input=stdin, text=True, capture_output=True,
                          timeout=hook["timeout"], env={**env, "CLAUDE_PLUGIN_ROOT": str(MODULE)})


def run(command, tool="Bash", harness="claude", agent_id=None, **extra):
    ev = {"session_id": "s", "cwd": "/", "hook_event_name": "PreToolUse", "tool_name": tool,
          "tool_input": {"command": command, **extra}}
    if agent_id:
        ev["agent_id"] = agent_id
    return fire(json.dumps(ev), **({SESSION_VARS[harness]: "s"} if harness in SESSION_VARS else {}))


def passes(command, **kw):
    p = run(command, **kw)
    return p.returncode == 0 and p.stderr == ""


@pytest.mark.parametrize("command", [
    "sleep 60 && kubectl get pods",
    "  sleep 10; curl -s localhost:8080/health",
    "sleep 1m && echo done",
    "sleep 12.5\ncat log",
    "cd /srv/app && sleep 30 && docker ps",
    "cd 'my dir'; cd sub && sleep 55; tail -5 out.log",
    "docker start db; sleep 20; docker ps",                             # between commands
    "(./serve > serve.log 2>&1 &); sleep 20; tail serve.log",           # only the group is in the background
    "docker start db && \\\n  sleep 20 && docker ps",
    "for s in a b; do ./start $s; done; sleep 60; tail *.log",          # after a loop, not in it
    "for i in $(seq 100); do sleep 5; done; ls out",                    # a loop that looks at nothing is one sleep
    "for i in $(seq 1 30)\ndo\n  sleep 1\ndone\ncat log",
    "for i in {1..4}; do sleep 5; done && cat log",
])
def test_blocks_a_fixed_wait_before_a_command(command):
    p = run(command)
    assert p.returncode == 2
    assert "a fixed wait guesses the timing. Nothing ran." in p.stderr and "for i in $(seq 60)" in p.stderr


@pytest.mark.parametrize("command", [
    "sleep 2 && curl localhost:8080",
    "sleep 5; tail -5 out.log",                                         # as short as the block itself
    "remove-label x; sleep 8; add-label x",
    "sleep 30 &",
    "sleep 30 > /dev/null 2>&1 & echo started",
    "(sleep 50; kill $w) & wait $w",
    "( jq -n '{}'; sleep 100 ) | server --stdin",                       # holds the server's input open
    "sleep 100 | server --stdin",
    "echo sleep 60",
    "pgrep -fl 'x; sleep 300; y'",
    "sleepy 60; ls",
    "for i in 1 2 3; do check && break; sleep 30; done; cat log",
    "for i in $(seq 8); do sleep 1; done; cat log",                     # 8 s in all
    "for i in 1 2 3; do sleep 100 & done; ps",
    "(cat calls; for i in $(seq 60); do sleep 1; done) | server --stdin",
    "for i in $(seq 9); do if check; then echo done; exit 0; fi; sleep 10; done; echo late",
    "for i in $(seq 9); do for f in a b; do test -s $f; done && break; sleep 10; done; cat a b",
    "for i in $(seq 9); do done=1; for p in 1 2; do busy $p && done=0; done; [ $done = 1 ] && break; sleep 60; done; ls",
    "cat > wait.sh <<'EOF'\nsleep 60\ncurl localhost\nEOF\nchmod +x wait.sh",
    "# sleep 60; then look\nls",
])
def test_allows_what_is_not_a_fixed_wait(command):
    assert passes(command)


@pytest.mark.parametrize("command", [
    "python3 app.py & p=$!; sleep 12; kill $p",
    "./app > app.log 2>&1 &\np=$!\nsleep 12\nkill -TERM \"$p\"\ncat app.log",
    "./app & sleep 1m && kill -9 $!; wait",
    "(cd app && ./serve) & p=$!; sleep 12; kill $p",                    # a group in the background
    "(./serve > serve.log 2>&1 & echo $! > pid); sleep 20; kill $(cat pid)",
    "while :; do curl -s localhost; done & p=$!; sleep 30; kill $p",    # a loop in the background
    "for i in 1 2 3; do ./load $i & done; sleep 30; kill $(jobs -p)",   # a loop that starts them
    'for i in 1 2 3; do ./load $i & pids="$pids $!"; done; sleep 30; kill $pids',
    './app & sleep 12; kill "$!"',
    "./app & sleep 12; kill -9 %1",
    "./app & p=$!; for i in $(seq 30); do sleep 1; done; kill $p",
])
def test_allows_running_a_program_for_a_set_time(command):
    assert passes(command)


@pytest.mark.parametrize("command", [
    "sleep 60; kill $p",                                                # this call started nothing
    "make > log 2>&1 && sleep 60; kill $p",                             # nor did a redirect or `&&`
    "make &> log; sleep 60; kill $p",
    'x="$(curl -s "http://h/?a=1&b=2")"; sleep 60; kill $p',            # nor did an `&` in quotes, a sum or a `${}`
    'echo "$(grep "a & b" f)"; sleep 60; kill $p',
    "echo $((a & b)); sleep 60; kill $p",
    "echo ${x//&/ and }; sleep 60; kill $p",
    "sleep 60; kill $p; ./app & p=$!",                                      # started after the wait
    "./app & p=$!; sleep 60; kill -0 $p",                               # a check, not a stop
    "./app & p=$!; sleep 60; kill  -s 0 $p && echo up",
    "./app & p=$!; sleep 60; curl localhost; kill $p",                  # a guess that the app is up
    "./app & p=$!; sleep 60; killport 80",
    "./app & p=$!; sleep 12; kill $p; sleep 60; gh pr checks 5",        # only the first is a run time
])
def test_blocks_a_wait_that_no_stop_ends(command):
    assert run(command).returncode == 2


@pytest.mark.parametrize("command", ["sleep 45", "sleep 14;", "for i in $(seq 9); do sleep 5; done"])
def test_a_sleep_alone_is_a_deliberate_delay_on_claude_code(command):
    assert passes(command) and passes(command, agent_id="a")


@pytest.mark.parametrize("harness", ["pi", "dsh"])
def test_a_sleep_alone_is_blocked_where_agents_poll_with_it(harness):
    assert run("sleep 45", harness=harness).returncode == 2


@pytest.mark.parametrize("command", [
    "cd /tmp/x; until grep -q '^rc=' gate.log; do sleep 5; done; tail -8 gate.log",
    "while true; do curl -sf localhost:8080 && break; sleep 2; done",
    "gh pr view 1 && until gh pr checks 1; do sleep 30; done",
    "while ! test -f out.json\ndo\n  sleep 1\ndone",
    "until timeout 5 curl -sf localhost:8080; do sleep 5; done",        # limits one check, not the loop
    "echo '((' ; until test -s out; do sleep 5; done",
    "while true; do for f in a b; do test -s $f && echo $f; done; sleep 30; done",
    "until ready; do for i in 1 2 3; do sleep 5; done; done",           # the inner loop ends, the outer does not
    'until ready; do echo "$(date +%s) not yet"; sleep 5; done',        # tells the time, compares nothing
    "until ready; do echo $(date +%T) not yet; sleep 5; done",
    "until (ready) & do sleep 5; done",
])
def test_blocks_a_poll_loop_without_a_limit(command):
    p = run(command)
    assert p.returncode == 2 and "without a limit" in p.stderr and "for i in $(seq 60)" in p.stderr


@pytest.mark.parametrize("command", [
    "timeout 300 bash -c 'until curl -sf x; do sleep 5; done'",
    "timeout -k 5 10m sh -c 'while ! test -f a; do sleep 1; done'",
    "for i in $(seq 60); do gh pr checks 1 && break; sleep 5; done",
    "n=0; until test -s out || [ $n -ge 57 ]; do sleep 10; n=$((n+1)); done; cat out",
    "end=$((SECONDS+570)); until test -s out || [ $SECONDS -ge $end ]; do sleep 5; done; cat out",
    "while [ $(date +%s) -lt $end ]; do check && break; sleep 40; done",
    'while [ "$(date +%s)" -lt "$end" ]; do check && break; sleep 40; done',
    'until test -s out || [ "$SECONDS" -ge 300 ]; do sleep 5; done; cat out',
    'while :; do check && break; [ "$((n+=1))" -gt 60 ] && exit 4; sleep 5; done',
    'until [ "$(date -u +%H%M)" -ge 1935 ]; do sleep 10; done; ./next',
    "while [ $(date -u +%s) -lt $end ]; do check && break; sleep 40; done",
    '(until [ "$((n+=1))" -gt 9 ]; do sleep 5; done; ./next; sleep 60; ls) & echo queued',
    "while read -r pr; do gh pr view $pr; sleep 2; done < prs.txt",      # ends with its input
    "while read -r f; do echo \"$f\"; done < list.txt",
    "until grep -q ready log; do sleep 2; done & w=$!; ./serve; kill $w",
    "(until test -s a; do sleep 10; done; ./next) > next.log 2>&1 &\necho queued",
    "cat > wait.sh <<'EOF'\nwhile true; do\n  check && break\n  sleep 5\ndone\nEOF",
    "python3 - <<E\ns = '''\nuntil ready; do\n  sleep 1\ndone\n'''\nE",
    "git log --grep while; sleep 2",
])
def test_allows_loops_that_end_or_do_not_run_here(command):
    assert passes(command)


def test_background_calls_and_other_tools_pass():
    assert passes("sleep 60 && echo", run_in_background=True)
    assert passes("until grep -q done log; do sleep 5; done", run_in_background=True)
    assert passes("sleep 60; ls", tool="Edit")


def test_monitor_calls_arrive_under_their_own_name_and_pass():
    assert ENTRY["matcher"] == "Bash|Monitor"   # with "Bash" alone they arrive as Bash
    assert passes("while true; do gh pr checks 1; sleep 30; done", tool="Monitor")


def test_the_message_names_only_what_this_harness_has():
    text = {h: run("sleep 60; tail out.log", harness=h).stderr for h in ("claude", "pi", "dsh")}
    text["subagent"] = run("sleep 60; tail out.log", agent_id="a").stderr
    assert "run_in_background" in text["claude"] and "end your turn" in text["claude"]
    # A foreground subagent loses its background tasks when it ends, so it is not told to end its turn.
    assert not any("run_in_background" in text[h] or "end your turn" in text[h] for h in ("subagent", "pi"))
    assert "Background subagent" in text["dsh"] and "`job_output` is a tool" in text["dsh"]
    assert not any("job_output" in text[h] or "dsh" in text[h] for h in ("claude", "subagent", "pi"))
    # Its own call passes on Claude Code only, so only there is it offered.
    assert [h for h in text if "rate limit" in text[h]] == ["claude", "subagent"]
    # Asked to wait 75 s, an agent that read "only for a rate limit" gave up instead.
    assert "or the user asked for it): a `sleep` as its own call is allowed" in text["subagent"]


@pytest.mark.parametrize("command", ["sleep 60; gh pr checks 7",
                                     "until gh run view 7 | grep -q success; do sleep 30; done"])
def test_a_wait_for_a_pr_names_its_own_watch(command):
    assert "gh pr checks <pr> --watch" in run(command).stderr


def test_other_waits_do_not_name_a_pr_watch():
    assert "gh pr" not in run("sleep 60; tail out.log").stderr


def test_a_run_of_redirects_does_not_stall_the_hook():
    # Its time must not double with each `>`: the harness waits for the answer.
    assert passes("(x) " + ">" * 60 + " sleep 60")


@pytest.mark.parametrize("part", [" ", "\n", "&", "& ", "a & ", "a & sleep 9; ", "kill ", "; kill -", "$!"])
def test_a_long_command_does_not_stall_the_run_time_check(part):
    command = "a & sleep 12" + part * 4000 + " x"
    assert run(command).returncode in (0, 2)  # an answer, within the timeout in hooks.json


def test_bad_stdin_fails_open():
    assert fire("{not json").returncode == 0
