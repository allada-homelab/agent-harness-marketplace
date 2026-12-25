import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "edit_lint.py"


@pytest.fixture
def stubs(tmp_path):
    """Install fake linters on a PATH that holds nothing else. Each records its argv and cwd."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "calls.log"

    def make(name, out="", rc=0, where=bindir):
        where.mkdir(parents=True, exist_ok=True)
        p = where / name
        p.write_text(f"#!/bin/sh\necho \"$(pwd)|{name} $*\" >> '{log}'\nprintf '%b\\n' '{out}'\nexit {rc}\n")
        p.chmod(0o755)
        return p

    def calls():
        return log.read_text().splitlines() if log.exists() else []

    make.calls = calls
    make.bindir = bindir
    return make


def fire(tmp_path, file_path, stubs=None, tool="Edit", cwd=None, claude=False, path=None, session="s",
         tool_input=None, response=""):
    ev = {"session_id": session, "cwd": str(cwd or tmp_path), "hook_event_name": "PostToolUse", "tool_name": tool,
          "tool_input": {"file_path": str(file_path), **(tool_input or {})}, "tool_response": response}
    env = {"PATH": path if path is not None else str(stubs.bindir), "HOME": str(tmp_path),
           "XDG_CACHE_HOME": str(tmp_path / "cache"),
           "CLAUDECODE": "1"}  # also set in a pi or dsh that a Claude session started
    if claude:
        ev["tool_response"] = {"originalFile": None}
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(ev), env=env, text=True, capture_output=True)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"] if p.stdout.strip() else None


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_shell_findings_are_reported(tmp_path, stubs):
    stubs("shellcheck", out="x.sh:2:1: warning: quote this [SC2086]", rc=1)
    f = write(tmp_path / "x.sh", "#!/bin/bash\necho $a\n")
    ctx = fire(tmp_path, f, stubs)
    assert "shellcheck reported issues" in ctx and "SC2086" in ctx
    assert "-S warning" in stubs.calls()[0]


def test_clean_file_is_silent(tmp_path, stubs):
    stubs("shellcheck", rc=0)
    assert fire(tmp_path, write(tmp_path / "x.sh", "echo hi\n"), stubs) is None


def test_shebang_decides_extensionless_and_zsh(tmp_path, stubs):
    stubs("shellcheck", out="finding", rc=1)
    assert fire(tmp_path, write(tmp_path / "tool", "#!/usr/bin/env bash\necho $a\n"), stubs)
    assert fire(tmp_path, write(tmp_path / "zshy.sh", "#!/usr/bin/env zsh\necho $a\n"), stubs) is None
    assert fire(tmp_path, write(tmp_path / "rc.zsh", "echo $a\n"), stubs) is None
    assert fire(tmp_path, write(tmp_path / "notes", "plain text\n"), stubs) is None
    assert len(stubs.calls()) == 1


def test_workflow_runs_actionlint_from_repo_root(tmp_path, stubs):
    stubs("actionlint", out="ci.yml:3:5: bad", rc=1)
    f = write(tmp_path / "repo" / ".github" / "workflows" / "ci.yml", "on: push\n")
    assert "actionlint" in fire(tmp_path, f, stubs)
    assert stubs.calls()[0].startswith(f"{tmp_path / 'repo'}|actionlint")


def test_k8s_manifest_runs_kubeconform_and_drops_schema_noise(tmp_path, stubs):
    f = write(tmp_path / "deploy.yaml", "apiVersion: apps/v1\nkind: Deployment\n")
    stubs("kubeconform", out="deploy.yaml - Deployment x failed validation: missing spec", rc=1)
    assert "failed validation" in fire(tmp_path, f, stubs)
    assert "-ignore-missing-schemas" in stubs.calls()[0]
    stubs("kubeconform", out="deploy.yaml - Foo x failed downloading schema", rc=1)
    assert "could not download the schema" in fire(tmp_path, f, stubs)
    assert fire(tmp_path, f, stubs) is None


def test_templated_yaml_is_skipped(tmp_path, stubs):
    stubs("kubeconform", out="noise", rc=1)
    f = write(tmp_path / "templates" / "svc.yaml", "apiVersion: v1\nkind: Service\nname: {{ .Values.x }}\n")
    assert fire(tmp_path, f, stubs) is None and stubs.calls() == []


def test_other_yaml_is_ignored(tmp_path, stubs):
    for name in ("shellcheck", "actionlint", "kubeconform", "ansible-lint"):
        stubs(name, out="x", rc=1)
    assert fire(tmp_path, write(tmp_path / "compose.yaml", "services: {}\n"), stubs) is None
    # ansible-lint would run the rules that the edited repo names
    assert fire(tmp_path, write(tmp_path / "roles" / "web" / "main.yml", "- hosts: all\n"), stubs) is None
    assert stubs.calls() == []


def test_js_checked_off_claude_and_skipped_on_claude(tmp_path, stubs):
    stubs("node", out="SyntaxError: Unexpected token", rc=1)
    f = write(tmp_path / "a.mjs", "export const = 1\n")
    assert "SyntaxError" in fire(tmp_path, f, stubs)
    assert fire(tmp_path, f, stubs, claude=True) is None
    assert len(stubs.calls()) == 1


def test_js_in_a_jsx_project_is_skipped(tmp_path, stubs):
    stubs("node", out="SyntaxError", rc=1)
    write(tmp_path / "web" / "package.json", json.dumps({"dependencies": {"react": "^19"}}))
    assert fire(tmp_path, write(tmp_path / "web" / "src" / "App.js", "const a = <div/>\n"), stubs) is None
    # a workspace that declares react in its root only
    write(tmp_path / "web" / "packages" / "ui" / "package.json", json.dumps({"name": "ui"}))
    assert fire(tmp_path, write(tmp_path / "web" / "packages" / "ui" / "B.js", "const a = <div/>\n"), stubs) is None
    write(tmp_path / "api" / "package.json", json.dumps({"name": "api"}))
    assert "SyntaxError" in fire(tmp_path, write(tmp_path / "api" / "a.js", "const = 1\n"), stubs)


def test_the_search_for_jsx_ends_at_the_root_of_the_disk(monkeypatch):
    spec = importlib.util.spec_from_file_location("edit_lint", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    monkeypatch.setattr(hook, "find_up", lambda start, name: f"/{name}")
    monkeypatch.setattr(hook, "read", lambda path: "{}")
    assert hook.uses_jsx("/app/a.js") is False


def test_ts_uses_local_tsc_and_reports_only_the_edited_file(tmp_path, stubs):
    proj = tmp_path / "proj"
    write(proj / "tsconfig.json", "{}")
    out = "src/a.ts(1,7): error TS2322: bad\\nsrc/b.ts(2,1): error TS1005: other"
    stubs("tsc", out=out, rc=2, where=proj / "node_modules" / ".bin")
    f = write(proj / "src" / "a.ts", "const x: number = 's'\n")
    ctx = fire(tmp_path, f, stubs)
    assert "src/a.ts(1,7)" in ctx and "src/b.ts" not in ctx
    assert "--noEmit" in stubs.calls()[0] and stubs.calls()[0].startswith(f"{proj}|tsc")
    assert fire(tmp_path, f, stubs, claude=True) is None


def test_ts_uses_the_tsc_of_the_monorepo_root(tmp_path, stubs):
    stubs("tsc", out="error TS5108: Option 'target=ES5' has been removed.", rc=2)  # another version, on PATH
    stubs("tsc", out="src/a.ts(1,7): error TS2322: bad", rc=2, where=tmp_path / "mono" / "node_modules" / ".bin")
    write(tmp_path / "mono" / "packages" / "p" / "tsconfig.json", "{}")
    f = write(tmp_path / "mono" / "packages" / "p" / "src" / "a.ts", "const x: number = 's'\n")
    assert "TS2322" in fire(tmp_path, f, stubs)


def test_ts_in_a_project_behind_a_symlink(tmp_path, stubs):
    write(tmp_path / "proj" / "tsconfig.json", "{}")
    f = write(tmp_path / "proj" / "a.ts", "const x: number = 's'\n")
    (tmp_path / "link").symlink_to(tmp_path / "proj")
    # like the real one: the path is relative to the real folder, from the folder of the tsconfig that it was given
    write(stubs.bindir / "tsc", f"""#!/bin/sh
case "$*" in *{tmp_path}/link/*) echo "../link/a.ts(1,7): error TS2322: bad";; *) echo "a.ts(1,7): error TS2322: bad";; esac
exit 2
""").chmod(0o755)
    assert "TS2322" in fire(tmp_path, tmp_path / "link" / "a.ts", stubs)


def test_a_ts_file_that_tsc_did_not_check_is_said_once(tmp_path, stubs):
    write(tmp_path / "tsconfig.json", "{}")
    f = write(tmp_path / "a.ts", "const x: number = 's'\n")
    stubs("tsc", out=f"/lib/lib.d.ts\\n{f}", rc=0)
    assert fire(tmp_path, f, stubs) is None  # checked, and clean
    stubs("tsc", out=f"{f}\\nb.ts(1,1): error TS2322: bad", rc=2)
    assert fire(tmp_path, f, stubs) is None  # only another file is wrong
    # a tsconfig.json that only names other ones, or a file outside its "include"
    stubs("tsc", out="/lib/lib.d.ts", rc=0)
    assert "the nearest tsconfig.json leaves this file out" in fire(tmp_path, f, stubs)
    assert fire(tmp_path, f, stubs) is None
    # tsc stops at settings that it does not take, and checks no file
    for n, error in enumerate(("tsconfig.json(1,44): error TS5110: Option module", "error TS18003: No inputs were found")):
        stubs("tsc", out=f"{error}\\n{f}", rc=2)
        assert error in fire(tmp_path, f, stubs, session=f"other{n}")


def test_ts_in_a_project_without_its_packages(tmp_path, stubs):
    write(tmp_path / "wt" / "tsconfig.json", "{}")
    f = write(tmp_path / "wt" / "a.ts", "import { z } from 'zod'\n")
    # as in a new worktree; the second error only follows from the first
    stubs("tsc", out="a.ts(1,19): error TS2307: Cannot find module \\0047zod\\0047\\na.ts(2,9): error TS7006: any", rc=2)
    assert "cannot see the packages of this project" in fire(tmp_path, f, stubs)
    assert fire(tmp_path, f, stubs) is None
    (tmp_path / "wt" / "node_modules").mkdir()
    assert "TS2307" in fire(tmp_path, f, stubs)  # the others are there, so this one is really missing


def test_ts_without_tsconfig_is_skipped(tmp_path, stubs):
    stubs("tsc", out="x", rc=2)
    assert fire(tmp_path, write(tmp_path / "loose.ts", "let a = 1\n"), stubs) is None


def test_a_linter_that_did_not_run_is_said_once_per_session(tmp_path, stubs):
    f = write(tmp_path / "x.sh", "echo $a\n")
    ctx = fire(tmp_path, f, stubs)  # no shellcheck on PATH
    assert "shellcheck is not installed" in ctx and "not linted" in ctx
    assert fire(tmp_path, f, stubs) is None
    stubs("shellcheck", out="bad option", rc=3)
    ctx = fire(tmp_path, f, stubs, session="other")
    assert "shellcheck failed (exit 3: bad option)" in ctx
    assert fire(tmp_path, f, stubs, session="other") is None


def test_a_linter_that_hangs_is_stopped_and_said(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("edit_lint", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    slow = tmp_path / "bin" / "shellcheck"
    write(slow, "#!/bin/sh\n/bin/sleep 8\n").chmod(0o755)  # the child keeps the output open
    monkeypatch.setenv("PATH", str(slow.parent))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setitem(hook.TIMEOUTS, "shellcheck", 0.2)
    f = write(tmp_path / "x.sh", "echo $a\n")
    ev = {"session_id": "s", "tool_name": "Edit", "tool_input": {"file_path": str(f)}}
    start = time.monotonic()
    assert "took longer than 0.2 s" in hook.lint(ev)
    assert hook.lint({**ev, "session_id": "t", "tool_response": {"originalFile": "echo $a\n"}})
    assert time.monotonic() - start < 6


# Flags every line that holds BAD, every UNUSED= line while no line says "use", and BROKEN as an error.
# Reads the file it is given, or stdin for "-", like the real one.
FAKE_SHELLCHECK = """#!/bin/sh
for last; do :; done
[ "$last" = - ] && name=- || { name=$last; exec < "$last"; }
/usr/bin/awk -v f="$name" '
  { line[NR] = $0 } /^use/ { used = 1 }
  END { for (i = 1; i <= NR; i++) {
    if (line[i] ~ /BAD/) { print f ":" i ":1: warning: bad thing [SC1]"; rc = 1 }
    if (line[i] ~ /UNUSED=/ && !used) { print f ":" i ":1: warning: unused [SC2]"; rc = 1 }
    if (line[i] ~ /BROKEN/) { print f ":" i ":1: error: cannot parse [SC3]"; rc = 1 } }
    exit rc }'
"""


def edited(tmp_path, stubs, before, old, new, harness="claude"):
    """Fire the hook for one edit, in the shape that harness sends."""
    write(stubs.bindir / "shellcheck", FAKE_SHELLCHECK).chmod(0o755)
    f = write(tmp_path / "x.sh", before.replace(old, new, 1))
    strings = {"old_string": old, "new_string": new}
    if harness == "claude":
        return fire(tmp_path, f, stubs, tool_input=strings, response={"originalFile": before})
    if harness == "pi-edits":
        strings["edits"] = [dict(strings)]
    return fire(tmp_path, f, stubs, tool_input=strings, response="edited")


@pytest.mark.parametrize("harness", ["claude", "dsh", "pi-edits"])
def test_only_what_the_edit_caused_is_told(tmp_path, stubs, harness):
    old_debt = "echo BAD\nUNUSED=1\n"
    assert edited(tmp_path, stubs, old_debt + "echo a\n", "echo a", "echo b", harness) is None
    # the old findings move down two lines and stay old
    assert edited(tmp_path, stubs, "echo a\n" + old_debt, "echo a", "echo b\n\necho c", harness) is None
    ctx = edited(tmp_path, stubs, old_debt + "echo a\n", "echo a", "echo a BAD", harness)
    assert ctx.splitlines()[1:] == ["3:1: warning: bad thing [SC1]"]  # one finding, without its path again
    # an untouched line can become wrong through the edit
    ctx = edited(tmp_path, stubs, "UNUSED=1\nuse it\n", "use it", "echo it", harness)
    assert ctx.splitlines()[1:] == ["1:1: warning: unused [SC2]"]


def test_an_error_is_told_until_it_is_gone(tmp_path, stubs):
    ctx = edited(tmp_path, stubs, "BROKEN\necho BAD\necho a\n", "echo a", "echo b")
    assert ctx.splitlines()[1:] == ["1:1: error: cannot parse [SC3]"]


def test_everything_is_told_when_the_text_before_is_unknown(tmp_path, stubs):
    # pi and dsh do not send the old text; a deletion leaves no place to put it back
    assert "bad thing" in edited(tmp_path, stubs, "echo BAD\nx\n", "x\n", "", "dsh")
    write(stubs.bindir / "shellcheck", FAKE_SHELLCHECK).chmod(0o755)
    f = write(tmp_path / "new.sh", "echo BAD\n")
    assert "bad thing" in fire(tmp_path, f, stubs, tool="Write", response={"type": "create", "originalFile": None})


def test_actionlint_findings_that_only_moved_are_old(tmp_path, stubs):
    # as actionlint 1.7.12 says it: a finding in a script has its line there, the second id the line of the first
    before = "on: push\n      - id: one\n        run: |\n          echo a\n          cd $A\n      - id: one\n"
    cd = "{}:9: shellcheck reported issue in this script: SC2164:warning:{}:1: cd can fail"
    twice = 'step ID "one" duplicates. previously defined at line:{},col:13'
    linter = f"case \"$*\" in *-stdin-filename*) /bin/cat '{tmp_path}/old';; *) /bin/cat '{tmp_path}/new';; esac"
    write(stubs.bindir / "actionlint", f"#!/bin/sh\n{linter}\nexit 1\n").chmod(0o755)

    def told(after, *findings):
        for name, lines in ("old", [cd.format(3, 2), "6:13: " + twice.format(2)]), ("new", findings):
            write(tmp_path / name, "".join(f"ci.yml:{ln}\n" for ln in lines))
        f = write(tmp_path / ".github" / "workflows" / "ci.yml", after)
        ctx = fire(tmp_path, f, stubs, response={"originalFile": before})
        return ctx.splitlines()[1:] if ctx else []

    assert told("name: x\n" + before, cd.format(4, 2), "7:13: " + twice.format(3)) == []
    # two equal findings in one script: the one on the new line is the new one
    new, old = cd.format(3, 1), cd.format(3, 2)
    assert told(before.replace("echo a", "cd $B"), new, old, "6:13: " + twice.format(2)) == [new]


def test_relative_path_resolves_against_event_cwd(tmp_path, stubs):
    stubs("shellcheck", out="finding", rc=1)
    write(tmp_path / "proj" / "x.sh", "echo $a\n")
    assert fire(tmp_path, "x.sh", stubs, cwd=tmp_path / "proj")


def test_long_output_is_truncated(tmp_path, stubs):
    stubs("shellcheck", out="y" * 9000, rc=1)
    ctx = fire(tmp_path, write(tmp_path / "x.sh", "echo\n"), stubs)
    assert ctx.endswith("(truncated)") and len(ctx) < 4300


def test_other_tools_missing_files_and_bad_stdin_are_silent(tmp_path, stubs):
    stubs("shellcheck", out="finding", rc=1)
    f = write(tmp_path / "x.sh", "echo $a\n")
    assert fire(tmp_path, f, stubs, tool="Bash") is None
    assert fire(tmp_path, tmp_path / "gone.sh", stubs) is None
    p = subprocess.run([sys.executable, str(HOOK)], input="not json", text=True, capture_output=True)
    assert p.returncode == 0 and p.stdout == ""


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck not installed")
def test_real_shellcheck_round_trip(tmp_path):
    f = write(tmp_path / "x.sh", "#!/bin/bash\ncd $1\n")
    ctx = fire(tmp_path, f, path=os.path.dirname(shutil.which("shellcheck")))
    assert ctx and "SC2164" in ctx  # cd without || exit is a warning; SC2086 (info) is filtered by -S warning


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck not installed")
def test_real_shellcheck_reads_the_old_text_with_the_repo_settings(tmp_path):
    write(tmp_path / ".shellcheckrc", "enable=quote-safe-variables\n")
    f = write(tmp_path / "sub" / "x.sh", "#!/bin/bash\ncd $1\necho hi\ncd $2\n")
    before = "#!/bin/bash\ncd $1\necho hi\n"
    ctx = fire(tmp_path, f, path=os.path.dirname(shutil.which("shellcheck")), response={"originalFile": before})
    assert [ln.split(":")[0] for ln in ctx.splitlines()[1:]] == ["4"]


@pytest.mark.skipif(not shutil.which("actionlint"), reason="actionlint not installed")
def test_real_actionlint_reads_the_old_text(tmp_path):
    before = "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ${{ foo.a }}\n"
    f = write(tmp_path / ".github" / "workflows" / "ci.yml", before + "      - run: echo ${{ bar.a }}\n")
    ctx = fire(tmp_path, f, path=os.path.dirname(shutil.which("actionlint")), response={"originalFile": before})
    assert 'undefined variable "bar"' in ctx and 'undefined variable "foo"' not in ctx
