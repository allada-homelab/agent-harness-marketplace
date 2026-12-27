"""`load` imports one of our scripts under a name of its own; `world` is a computer with a fake `gh` and empty folders."""
import copy
import importlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

MODULE = Path(__file__).resolve().parent.parent
SCRIPTS = MODULE / "scripts"
NOW = 1798127000   # 2026-12-24 15:43:20 UTC
GH = """#!{python}
import json, sys
from pathlib import Path
here = Path(__file__).parent
asked = " ".join(sys.argv[1:]) + ("" if sys.stdin.isatty() else sys.stdin.read())
with open(here / "asked.jsonl", "a") as f: f.write(json.dumps(asked) + "\\n")
for a in json.loads((here / "answers.json").read_text()):
    if all(part in asked for part in a["when"]):
        sys.stdout.write(a["out"]); sys.stderr.write(a["err"]); sys.exit(a["rc"])
sys.stderr.write("the fake gh has no answer for: " + asked); sys.exit(97)
"""


@pytest.fixture
def load():
    """load("rows") -> scripts/rows.py. All modules' tests share one process, so our scripts leave `sys.modules` again."""
    ours = [p.stem for p in SCRIPTS.glob("*.py")]
    kept = {n: sys.modules.pop(n) for n in ours if n in sys.modules}
    sys.path.insert(0, str(SCRIPTS))
    yield importlib.import_module
    sys.path.remove(str(SCRIPTS))
    for n in ours:
        sys.modules.pop(n, None)
    sys.modules.update(kept)


@pytest.fixture
def world(tmp_path, monkeypatch):
    """`answers(out, *when)`: what gh prints when the call and its input hold all of `when`; the first that fits wins.
    `forget()`: no answers any more. `asked()`: every call so far. `run("list")`: bin/software-factory.
    `settings(user=…, account=…)`: writes the two files."""
    bin_, config, state, claude = (tmp_path / n for n in ("bin", "config", "state", "claude"))
    for d in (bin_, config, claude / "sessions"):
        d.mkdir(parents=True)
    gh = bin_ / "gh"
    gh.write_text(GH.replace("{python}", sys.executable))
    gh.chmod(0o755)
    known = []
    (bin_ / "answers.json").write_text("[]")
    for name in [*os.environ]:   # the tests may run in a Claude Code session of any kind
        if name.startswith("CLAUDE_"):
            monkeypatch.delenv(name)
    for name, value in {"SOFTWARE_FACTORY_GH": gh, "SOFTWARE_FACTORY_CONFIG": config, "SOFTWARE_FACTORY_STATE": state, "CLAUDE_CONFIG_DIR": claude,
                        "DUAL_REVIEW_RUNS": tmp_path / "runs", "CLAUDE_CODE_SESSION_ID": "here", "HOME": tmp_path}.items():
        monkeypatch.setenv(name, str(value))

    def answers(out, *when, err="", rc=0):
        known.append({"when": list(when), "out": out if isinstance(out, str) else json.dumps(out), "err": err, "rc": rc})
        (bin_ / "answers.json").write_text(json.dumps(known))

    def asked():
        path = bin_ / "asked.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def files(user=None, account=None):
        for name, body in (("user.toml", user), ("account.toml", account)):
            if body is not None:
                (config / name).write_text(body)

    def run(*args, stdin="", env=None):
        return subprocess.run([sys.executable, str(MODULE / "bin/software-factory"), *args], input=stdin, text=True,
                              capture_output=True, timeout=30, env={**os.environ, **(env or {})})

    return SimpleNamespace(answers=answers, forget=known.clear, asked=asked, settings=files, run=run, tmp=tmp_path,
                           config=config, state=state, claude=claude, gh=gh, now=NOW)


@pytest.fixture
def utc(monkeypatch):
    """This computer's own time is UTC. Another zone that a test sets with `monkeypatch` goes with it."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def started():
    """started(env): the id of a program that runs and was started with only these variables."""
    if not Path("/proc/self/environ").exists():
        pytest.skip("only Linux shows what a program was started with")
    running = []

    def start(env):
        running.append(subprocess.Popen(["sleep", "60"], env=env))
        while not Path(f"/proc/{running[-1].pid}/environ").read_bytes():   # empty for a moment, up to 24 ms were seen
            pass
        return str(running[-1].pid)
    yield start
    for one in running:
        one.kill()
        one.wait()


@pytest.fixture
def clone(tmp_path):
    """clone("mona/hello", "octocat/hello"): a folder whose clone knows these repos."""
    def make(*repos):
        folder = tmp_path / "clones" / repos[0]
        subprocess.run(["git", "init", "-q", folder], check=True)
        for repo in repos:
            subprocess.run(["git", "-C", folder, "remote", "add", repo.partition("/")[0],
                            f"git@github.com:{repo}.git"], check=True)
        return str(folder)
    return make


NODE = {   # what GitHub's GraphQL gives for a pull request that is green and needs nobody's review
    "number": 7, "title": "Say hello", "url": "https://github.com/octocat/hello/pull/7", "state": "OPEN", "isDraft": False,
    "headRefName": "feat/hello", "baseRefName": "main", "headRefOid": "a7" * 20, "body": "", "createdAt": "2026-12-24T10:00:00Z",
    "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": None, "additions": 12, "deletions": 3,
    "author": {"login": "octocat"},
    "baseRepository": {"nameWithOwner": "octocat/hello", "viewerPermission": "ADMIN", "mergeCommitAllowed": True, "marker": None,
                       "defaultBranchRef": {"name": "main", "refUpdateRule": None, "rules": {"nodes": []}}},
    "labels": {"nodes": []}, "reviews": {"nodes": []}, "comments": {"nodes": []},
    "reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": []},
    "files": {"totalCount": 1, "nodes": [{"path": "hello.py", "additions": 12, "deletions": 3}]},
    "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"pageInfo": {"hasNextPage": False}, "nodes": [
        {"__typename": "CheckRun", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS",
         "startedAt": "2026-12-24T10:01:00Z", "detailsUrl": "", "checkSuite": {"workflowRun": None}}]}}}}]},
    "history": {"totalCount": 1, "nodes": [{"commit": {"oid": "a7" * 20, "committedDate": "2026-12-24T10:00:00Z", "messageHeadline": "Say hello",
                                      "author": {"name": "Octo Cat"}, "parents": {"totalCount": 1}}}]},
    "first": {"nodes": [{"commit": {"author": {"name": "Octo Cat"}}}]},
}


@pytest.fixture
def node():
    """node(8, repo="octocat/notes", isDraft=True): GitHub's answer for one pull request, for `world.answers`."""
    def make(number=7, repo="octocat/hello", **over):
        n = copy.deepcopy(NODE)
        n.update(number=number, url=f"https://github.com/{repo}/pull/{number}", headRefOid=f"{number:040x}",
                 headRefName=f"feat/{number}")
        n["baseRepository"]["nameWithOwner"] = repo
        n["history"]["nodes"][0]["commit"]["oid"] = n["headRefOid"]
        n.update(over)
        return n
    return make


@pytest.fixture
def pr(node, load):
    """pr(8, repo="octocat/notes", session="session_01Example"): one pull request as `my_prs.search` returns it."""
    def make(number=7, repo="octocat/hello", **over):
        raw = {k: v for k, v in over.items() if k in NODE and k not in ("labels", "reviews", "comments")}
        p = node(number, repo, **raw)
        p.update(repo=repo, ref=f"{repo.split('/')[1]}#{number}", default="main", marker=None, labels=set(), paths=["hello.py"],
                 big=False, shas=[p["headRefOid"]], first_author="Octo Cat", last_author="Octo Cat",
                 pushed="2026-12-24T10:00:00Z", session=None, onto=None, reviews=[], comments=[], approval=[],
                 **load("lines").read(p["body"], repo))
        p.update({k: v for k, v in over.items() if k not in raw})
        return p
    return make
