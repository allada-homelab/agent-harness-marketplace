import json
import os
import re
import stat
import shutil
import subprocess
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / "skills" / "browser" / "agent-browser.json"


def test_doctor_ok_json(sandbox, run):
    r = run(sandbox, "doctor", "--json")
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert d["ok"] is True
    assert d["agentBrowser"] == "0.45.1"
    assert d["chrome"].endswith("chrome-linux64/chrome")


def test_doctor_reports_missing_chrome(sandbox, run):
    home, _, chrome = sandbox
    (home / ".browserctl" / "chrome" / "current").unlink()
    r = run(sandbox, "doctor", "--json")
    assert r.returncode == 2
    d = json.loads(r.stdout)
    assert d["ok"] is False
    assert any("chrome" in p.lower() for p in d["problems"])


def test_run_auto_composes_flags_and_creates_profile(sandbox, run, argv):
    home, _, chrome = sandbox
    r = run(sandbox, "run", "--identity", "work", "--session", "s1", "--", "open", "https://example.com")
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    profile = home / ".browserctl" / "profiles" / "work"
    assert a == [
        "--session", "s1",
        "--config", str(CONFIG),
        "--profile", str(profile),
        "--executable-path", str(chrome),
        "--pin-tab",
        "--idle-timeout", "30m",
        "open", "https://example.com",
    ]
    assert profile.is_dir()
    assert stat.S_IMODE(profile.stat().st_mode) == 0o700


def test_run_hybrid_is_headed_without_idle_timeout(sandbox, run, argv):
    r = run(sandbox, "run", "--identity", "work", "--mode", "hybrid", "--session", "s1", "--", "open", "https://example.com", env={"DISPLAY": ":0"})
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    assert "--headed" in a
    assert "--idle-timeout" not in a


def test_run_hybrid_refuses_without_a_display(sandbox, run):
    home, _, _ = sandbox
    r = run(sandbox, "run", "--identity", "work", "--mode", "hybrid", "--session", "s1", "--", "open", "https://example.com")
    assert r.returncode == 2
    assert "no display" in r.stderr
    assert not (home / "ab-argv.json").exists()


def test_run_hands_the_sandbox_helper_to_agent_browser(sandbox, run):
    home, _, _ = sandbox
    r = run(sandbox, "run", "--identity", "work", "--session", "s1", "--", "get", "url")
    assert r.returncode == 0, r.stderr
    assert (home / "ab-sandbox.txt").read_text() == "/fake/chrome-sandbox"


def test_run_default_session_is_identity_plus_cwd_hash(sandbox, tmp_path, run, argv):
    cwd = tmp_path / "proj"
    cwd.mkdir()
    r = run(sandbox, "run", "--identity", "work", "--", "get", "url", cwd=cwd)
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    sess = a[a.index("--session") + 1]
    assert sess.startswith("work-") and len(sess) == len("work-") + 8


def test_run_refuses_without_chrome(sandbox, run):
    home, _, _ = sandbox
    (home / ".browserctl" / "chrome" / "current").unlink()
    r = run(sandbox, "run", "--identity", "work", "--session", "s1", "--", "get", "url")
    assert r.returncode == 2
    assert "agent-browser install" in r.stderr


def test_run_rejects_bad_identity(sandbox, run):
    r = run(sandbox, "run", "--identity", "../evil", "--", "get", "url")
    assert r.returncode == 2


def test_run_refuses_passthrough_flag_that_repoints_the_launcher(sandbox, run):
    home, _, _ = sandbox
    r = run(sandbox, "run", "--identity", "work", "--session", "s1", "--", "--profile", "x", "open", "https://example.com")
    assert r.returncode == 2
    assert "--profile" in r.stderr
    assert not (home / "ab-argv.json").exists()


def test_run_locks_an_existing_profile_dir_to_0700(sandbox, run):
    home, _, _ = sandbox
    profile = home / ".browserctl" / "profiles" / "work"
    profile.mkdir(parents=True)
    profile.chmod(0o755)
    r = run(sandbox, "run", "--identity", "work", "--session", "s1", "--", "get", "url")
    assert r.returncode == 0, r.stderr
    assert stat.S_IMODE(profile.stat().st_mode) == 0o700


def test_identities_lists_profiles(sandbox, run):
    home, _, _ = sandbox
    for n in ("work", "scratch"):
        (home / ".browserctl" / "profiles" / n).mkdir(parents=True)
    (home / ".browserctl" / "profiles" / "stray.json").write_text("{}")
    r = run(sandbox, "identities")
    assert r.stdout.split() == ["scratch", "work"]


def test_export_wraps_state_save(sandbox, run, argv):
    r = run(sandbox, "export", "--identity", "work", "--session", "s1", "--out", "auth.json")
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    assert a[-3:] == ["state", "save", "auth.json"]


def test_chrome_env_override_wins(sandbox, tmp_path, run, argv):
    alt = tmp_path / "alt-chrome"
    alt.write_text("#!/bin/sh\n")
    alt.chmod(0o755)
    r = run(sandbox, "run", "--identity", "work", "--session", "s1", "--", "get", "url", env={"BROWSERCTL_CHROME": str(alt)})
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    assert a[a.index("--executable-path") + 1] == str(alt)


# --- attach: drive a browser someone else owns (the user's Chrome via CDP) ---


def test_attach_cdp_composes_cdp_and_pin_tab_without_profile(sandbox, run, argv):
    r = run(sandbox, "attach", "--identity", "work", "--session", "s1", "--cdp", "9222", "--", "open", "https://example.com")
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    assert a == ["--session", "s1", "--config", str(CONFIG), "--pin-tab", "--cdp", "9222", "open", "https://example.com"]
    # externally-owned browser: no profile/executable-path, and no Chrome needed
    assert "--profile" not in a
    assert "--executable-path" not in a


def test_attach_auto_connect_without_cdp(sandbox, run, argv):
    r = run(sandbox, "attach", "--identity", "work", "--session", "s1", "--auto-connect", "--", "get", "url")
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    assert a == ["--session", "s1", "--config", str(CONFIG), "--pin-tab", "--auto-connect", "get", "url"]


def test_attach_takes_the_command_without_dashes(sandbox, run, argv):
    r = run(sandbox, "attach", "--cdp", "9222", "click", "@e3", "--observe")
    assert r.returncode == 0, r.stderr
    assert argv(sandbox)[-5:] == ["--cdp", "9222", "click", "@e3", "--observe"]


def test_attach_needs_cdp_or_auto_connect(sandbox, run):
    r = run(sandbox, "attach", "--identity", "work", "--session", "s1", "--", "get", "url")
    assert r.returncode == 2
    assert "--cdp" in r.stderr


def test_attach_rejects_both_cdp_and_auto_connect(sandbox, run):
    r = run(sandbox, "attach", "--identity", "work", "--session", "s1", "--cdp", "9222", "--auto-connect", "--", "get", "url")
    assert r.returncode == 2
    assert "not both" in r.stderr


def test_attach_refuses_passthrough_flag_that_repoints_the_launcher(sandbox, run):
    r = run(sandbox, "attach", "--identity", "work", "--session", "s1", "--cdp", "9222", "--", "--profile", "x", "get", "url")
    assert r.returncode == 2
    assert "--profile" in r.stderr


def test_doctor_reports_a_chrome_that_cannot_start_sandboxed(sandbox, tmp_path, run):
    broken = tmp_path / "chrome-nnp"
    broken.write_text("#!/bin/sh\necho 'The setuid sandbox is not running as root. Common causes:' >&2\nexit 134\n")
    broken.chmod(0o755)
    r = run(sandbox, "doctor", "--json", env={"BROWSERCTL_CHROME": str(broken)})
    assert r.returncode == 2
    d = json.loads(r.stdout)
    assert any("setuid sandbox is not running as root" in p for p in d["problems"])


def test_run_refuses_passthrough_args_that_could_disable_the_sandbox(sandbox, run):
    home, _, _ = sandbox
    r = run(sandbox, "run", "--identity", "work", "--session", "s1", "--", "--args", "--no-sandbox", "open", "https://example.com")
    assert r.returncode == 2
    assert "--args" in r.stderr
    assert not (home / "ab-argv.json").exists()


# --- the short form: browserctl [options] <agent-browser command> ---


def test_a_command_alone_gets_a_browser_that_keeps_nothing(sandbox, tmp_path, run, argv):
    home, _, chrome = sandbox
    cwd = tmp_path / "proj"
    cwd.mkdir()
    r = run(sandbox, "open", "https://example.com", cwd=cwd)
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    assert a[0] == "--session" and a[1].startswith("page-")
    assert a[2:] == ["--config", str(CONFIG), "--executable-path", str(chrome), "--pin-tab", "--idle-timeout", "30m", "open", "https://example.com"]
    assert not (home / ".browserctl" / "profiles").exists()


def test_two_directories_get_two_sessions(sandbox, tmp_path, run, argv):
    names = []
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
        run(sandbox, "open", "https://example.com", cwd=tmp_path / d)
        names.append(argv(sandbox)[1])
    assert names[0] != names[1]


def test_options_go_before_the_command_and_the_rest_is_passed_on_untouched(sandbox, run, argv):
    r = run(sandbox, "--identity", "work", "--session", "s1", "click", "@e3", "--observe", "--button", "right")
    assert r.returncode == 0, r.stderr
    a = argv(sandbox)
    assert a[:2] == ["--session", "s1"]
    assert "--profile" in a
    assert a[-5:] == ["click", "@e3", "--observe", "--button", "right"]


def test_a_session_after_the_command_says_where_it_goes(sandbox, run):
    r = run(sandbox, "open", "https://example.com", "--session", "s1")
    assert r.returncode == 2
    assert "browserctl --session <name> open <url>" in r.stderr


def test_an_unknown_option_before_the_command_is_refused(sandbox, run):
    r = run(sandbox, "--headless", "open", "https://example.com")
    assert r.returncode == 2
    assert "unknown option --headless" in r.stderr


def test_close_needs_no_identity(sandbox, run, argv):
    r = run(sandbox, "close")
    assert r.returncode == 0, r.stderr
    assert argv(sandbox)[-1] == "close"


def test_attach_never_shares_a_session_with_the_agents_own_browser(sandbox, run, argv):
    sessions = set()
    for args in (["open", "x"], ["attach", "--cdp", "9222", "open", "x"], ["--identity", "work", "open", "x"],
                 ["attach", "--identity", "work", "--cdp", "9222", "open", "x"]):
        assert run(sandbox, *args).returncode == 0
        sessions.add((args[0] == "attach", argv(sandbox)[1]))
    assert len(sessions) == 3  # one for both attach calls, one for each own browser
    assert len({name for _, name in sessions}) == 3


def test_an_identity_with_a_dot_gets_a_valid_session_name(sandbox, run, argv):
    assert run(sandbox, "--identity", "a.b", "open", "x").returncode == 0
    assert re.fullmatch(r"[\w-]+", argv(sandbox)[1])


def test_connect_is_what_attach_is_for(sandbox, run):
    r = run(sandbox, "connect", "9222")
    assert r.returncode == 2
    assert "browserctl attach" in r.stderr


def test_an_option_that_would_do_nothing_is_refused(sandbox, run):
    for args in (["--json", "get", "url"], ["--cdp", "9222", "open", "x"], ["--auto-connect", "open", "x"]):
        r = run(sandbox, *args)
        assert r.returncode == 2 and args[0] in r.stderr, args


def test_much_output_on_stderr_arrives_whole(sandbox, run):
    r = run(sandbox, "open", "x", env={"FAKE_AB_NOISE": "3000000"})
    assert r.returncode == 0
    assert len(r.stderr) == 3000000


def test_a_stray_word_is_refused(sandbox, run):
    r = run(sandbox, "close", "everything")
    assert r.returncode == 2
    assert 'close does not take "everything"' in r.stderr


def test_help_is_an_answer_and_not_an_error(sandbox, run):
    for args in (["--help"], ["-h"], ["help"], [], ["run", "--help"]):
        r = run(sandbox, *args)
        assert r.returncode == 0, (args, r.stderr)
        assert "browserctl open" in r.stdout or "open <url>" in r.stdout


def test_help_of_a_command_is_agent_browsers(sandbox, run, argv):
    assert run(sandbox, "click", "--help").returncode == 0
    assert argv(sandbox)[-2:] == ["click", "--help"]


# --- the version, and what a failure says ---


def test_doctor_takes_a_newer_agent_browser_and_refuses_an_older_one(sandbox, run):
    for version, ok in (("0.45.1", True), ("0.45.10", True), ("0.46.0", True), ("1.0.0", True), ("0.45.0", False), ("0.9.9", False)):
        r = run(sandbox, "doctor", "--json", env={"FAKE_AB_VERSION": version})
        assert json.loads(r.stdout)["ok"] is ok, version


def test_a_failure_with_an_old_agent_browser_names_the_version(sandbox, run):
    r = run(sandbox, "open", "https://example.com", env={"FAKE_AB_EXIT": "1", "FAKE_AB_VERSION": "0.43.0"})
    assert r.returncode == 1
    assert "0.43.0 is too old" in r.stderr and "npm install" in r.stderr


def test_a_failure_of_the_page_adds_nothing(sandbox, run):
    r = run(sandbox, "click", "@e9", env={"FAKE_AB_EXIT": "1", "FAKE_AB_STDERR": "Unknown ref: e9\n"})
    assert r.returncode == 1
    assert r.stderr == "Unknown ref: e9\n"


def test_a_browser_that_does_not_start_is_explained(sandbox, tmp_path, run):
    broken = tmp_path / "chrome-broken"
    broken.write_text("#!/bin/sh\necho 'No usable sandbox!' >&2\nexit 134\n")
    broken.chmod(0o755)
    r = run(sandbox, "open", "https://example.com", env={
        "BROWSERCTL_CHROME": str(broken), "FAKE_AB_EXIT": "1", "FAKE_AB_NOT_STARTED": "1"})
    assert r.returncode == 1
    assert "Chrome cannot start with its sandbox here: No usable sandbox!" in r.stderr


def test_a_login_that_is_open_elsewhere_names_the_session(sandbox, run):
    home, _, _ = sandbox
    profile = home / ".browserctl" / "profiles" / "work"
    profile.mkdir(parents=True)
    chrome = subprocess.Popen(["sleep", "60"])  # its parent, this process, plays the session's daemon
    try:
        (profile / "SingletonLock").symlink_to(f"my-host-{chrome.pid}")
        r = run(sandbox, "--identity", "work", "open", "https://example.com", env={
            "FAKE_AB_EXIT": "1", "FAKE_AB_DAEMON": str(os.getpid()), "FAKE_AB_NOT_STARTED": "1"})
        own = run(sandbox, "--identity", "work", "--session", "holder", "click", "@e9", env={
            "FAKE_AB_EXIT": "1", "FAKE_AB_DAEMON": str(os.getpid())})
    finally:
        chrome.kill()
        chrome.wait()
    assert r.returncode == 1
    assert 'the login "work" is open in session "holder"' in r.stderr
    assert own.stderr == ""


def test_a_missing_agent_browser_says_how_to_install_it(sandbox, run):
    home, binp, _ = sandbox
    (binp / "agent-browser").unlink()
    (binp / "node").symlink_to(shutil.which("node"))
    r = run(sandbox, "open", "https://example.com", env={"PATH": f"{binp}:/usr/bin:/bin"})
    assert r.returncode == 2
    assert "npm install -g agent-browser" in r.stderr


# --- what may not be passed on ---


def test_a_config_file_cannot_bring_launch_flags_in(sandbox, run):
    home, _, _ = sandbox
    for args in (["open", "https://example.com", "--config", "x.json"], ["open", "https://example.com", "--config=x.json"],
                 ["run", "--identity", "work", "--", "--config", "x.json", "open", "https://example.com"]):
        r = run(sandbox, *args)
        assert r.returncode == 2
        assert "--config is reserved" in r.stderr
    assert not (home / "ab-argv.json").exists()


def test_reserved_flags_do_not_get_in_through_the_environment(sandbox, run):
    home, _, _ = sandbox
    env = {f"AGENT_BROWSER_{n}": "x" for n in ("ARGS", "CONFIG", "PROFILE", "SESSION", "CDP", "AUTO_CONNECT", "HEADED",
                                              "STATE", "RESTORE", "SESSION_NAME", "PROVIDER", "ENGINE", "OBSERVE")} | {"CI": "true"}
    for args in (["open", "https://example.com"], ["attach", "--cdp", "9222", "--", "open", "https://example.com"]):
        assert run(sandbox, *args, env=env).returncode == 0
        assert json.loads((home / "ab-env.json").read_text()) == ["AGENT_BROWSER_OBSERVE"]


def test_the_config_file_that_replaces_the_users_is_empty():
    assert json.loads(CONFIG.read_text()) == {}


def test_export_needs_an_identity(sandbox, run):
    r = run(sandbox, "export", "--out", "auth.json")
    assert r.returncode == 2
    assert "--identity" in r.stderr


# --- check-page ---


def _page(failed=None, **changes):
    """What agent-browser answers for a page without a fault, by command."""
    said = {
        "open": {"url": "http://localhost/"},
        "eval": {"result": {"screen": 393, "page": 393, "meta": True, "wide": []}},
        "errors": {"errors": []},
        "console": {"messages": []},
        "network requests": {"requests": [{"status": 200, "method": "GET", "url": "http://localhost/"}]},
        "a11y": {"violations": []},
    }
    said.update(changes)
    answers = {k: {"success": True, "result": v} for k, v in said.items()} | (failed or {})
    return {"FAKE_AB_BATCH": json.dumps(answers)}


def test_check_page_passes_a_page_without_a_fault(sandbox, tmp_path, run, argv):
    home, _, _ = sandbox
    out = tmp_path / "shots"
    r = run(sandbox, "check-page", "http://localhost/", "--out", str(out), env=_page())
    assert r.returncode == 0, r.stderr
    assert "no problems on http://localhost/" in r.stdout
    assert str(out / "desktop.png") in r.stdout and str(out / "phone.png") in r.stdout
    steps = json.loads((home / "ab-steps.json").read_text())
    assert ["open", "http://localhost/"] in steps
    assert argv(sandbox)[-1] == "close"  # its browser does not stay behind
    assert argv(sandbox)[1].startswith("check-")  # and is not the one the agent has open


def test_check_page_lists_each_kind_of_problem_once(sandbox, run):
    r = run(sandbox, "check-page", "http://localhost/", env=_page(
        eval={"result": {"screen": 393, "page": 656, "meta": True, "wide": ["table.prices"]}},
        errors={"errors": [{"text": "TypeError: x\n  at y"}] * 2},
        console={"messages": [{"type": "error", "text": "stale"}, {"type": "log", "text": "hello"}]},
        **{"network requests": {"requests": [
            {"status": 404, "method": "GET", "url": "http://localhost/a.png"},
            {"status": 404, "method": "GET", "url": "http://localhost/favicon.ico"},
            {"error": "net::ERR_CONNECTION_REFUSED", "method": "GET", "url": "http://localhost:1/"},
            {"error": "net::ERR_ABORTED (canceled)", "method": "GET", "url": "http://localhost/left"},
            {"method": "POST", "url": "http://localhost/still-open"}]}},
        a11y={"violations": [
            {"id": "image-alt", "impact": "critical", "help": "Images need text", "nodeCount": 3, "nodes": [{"target": "img"}]},
            {"id": "region", "impact": "moderate", "help": "Landmarks", "nodeCount": 1, "nodes": [{"target": "p"}]}]}))
    assert r.returncode == 1, r.stderr
    assert [line.strip() for line in r.stdout.splitlines()[:-1]] == [
        "6 problem(s) on http://localhost/",
        "error    TypeError: x at y",
        "console  stale",
        "request  404 GET http://localhost/a.png",
        "request  net::ERR_CONNECTION_REFUSED GET http://localhost:1/",
        "phone    656 px wide on a 393 px screen; sticking out: table.prices",
        "a11y     Images need text (image-alt, 3x): img",
    ]


def test_check_page_that_cannot_load_is_not_a_pass(sandbox, run):
    refused = {"success": False, "error": "Navigation failed: net::ERR_CONNECTION_REFUSED\nHint: --no-sandbox"}
    r = run(sandbox, "check-page", "http://localhost/", env=_page(failed={"open": refused}))
    assert r.returncode == 2
    assert "could not check http://localhost/: Navigation failed" in r.stderr
    assert "--no-sandbox" not in r.stderr


def test_a_file_becomes_an_address(sandbox, tmp_path, run, argv):
    home, _, _ = sandbox
    page = tmp_path / "a page.html"
    page.write_text("<title>x</title>")
    assert run(sandbox, "open", "a page.html", cwd=tmp_path).returncode == 0
    assert argv(sandbox)[-1] == page.resolve().as_uri()
    run(sandbox, "check-page", "a page.html", cwd=tmp_path, env=_page())
    assert ["open", page.resolve().as_uri()] in json.loads((home / "ab-steps.json").read_text())


def test_check_page_without_a_browser_says_what_is_missing(sandbox, run, argv):
    r = run(sandbox, "check-page", "http://localhost/", env={"FAKE_AB_NOT_STARTED": "1", "FAKE_AB_VERSION": "0.40.0"})
    assert r.returncode == 2
    assert "0.45.1" in r.stderr and "could not check" in r.stderr
    assert argv(sandbox)[-1] == "close"


def test_check_page_prints_a_bounded_list(sandbox, run):
    errors = [{"text": f"error {i} " + "x" * 1000} for i in range(100)]
    r = run(sandbox, "check-page", "http://localhost/", env=_page(errors={"errors": errors}))
    assert r.returncode == 1
    assert r.stdout.startswith("100 problem(s)") and "and 75 more" in r.stdout
    assert len(r.stdout) < 10_000


def test_check_page_refuses_what_it_would_ignore(sandbox, run, argv):
    for args in ([], ["--session", "mine", "http://localhost/"], ["--mode", "hybrid", "http://localhost/"], ["http://localhost/", "http://localhost/2"]):
        r = run(sandbox, "check-page", *args, env=_page())
        assert r.returncode == 2 and "check-page" in r.stderr, args
