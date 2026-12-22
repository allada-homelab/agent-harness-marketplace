import json
import subprocess
import sys
from pathlib import Path

from okf_testlib import GOOD_BODY, GOOD_META, SKILL, concept, okf, run

HINT = SKILL / "trigger-hint.py"
TRIGGERS = 'triggers:\n  commands: [lmcache, "docker compose up"]\n  paths: ["deploy/gpu/**", "*.service"]\n'


def hint(repo, event):
    return subprocess.run([sys.executable, str(HINT)], input=json.dumps(event), capture_output=True,
                          text=True, cwd=repo)


def call(repo, tool, arg, sid="s1", **extra):
    key = "command" if tool == "Bash" else "file_path"
    if key == "file_path":
        arg = str(repo / arg)
    r = hint(repo, {"session_id": sid, "cwd": str(repo), "tool_name": tool, "tool_input": {key: arg}, **extra})
    assert r.returncode == 0 and r.stderr == "", r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else None


def test_a_matching_command_injects_the_concept_once_per_session(repo):
    concept(repo, "gpu-ab-run", meta=GOOD_META + TRIGGERS)
    concept(repo, "plain")
    text = call(repo, "Bash", "ssh gpu1 sudo systemctl stop lmcache-server")
    assert "[gotcha] gpu-ab-run: Linked modules lose peer deps" in text
    assert "(.wiki/gpu-ab-run.md)" in text and "plain" not in text
    assert call(repo, "Bash", "lmcache --status") is None                 # once per session
    assert "gpu-ab-run" in call(repo, "Bash", "lmcache --status", sid="s2")
    assert "gpu-ab-run" in call(repo, "Bash", "lmcache", agent_id="a1")    # a subagent has its own context
    assert call(repo, "Bash", "docker compose up -d", sid="s3") is not None
    for miss in ("mylmcache start", "docker compose down", "echo hi"):
        assert call(repo, "Bash", miss, sid="s4") is None


def test_a_matching_path_injects_on_the_file_tools_only(repo):
    concept(repo, "gpu-ab-run", meta=GOOD_META + TRIGGERS)
    assert "gpu-ab-run" in call(repo, "Read", "deploy/gpu/pool/compose.yml")
    assert "gpu-ab-run" in call(repo, "Edit", "systemd/vllm.service", sid="s2")
    assert call(repo, "Read", "deploy/cpu/compose.yml", sid="s3") is None
    assert call(repo, "Grep", "deploy/gpu/x", sid="s3") is None            # not a file tool
    assert call(repo, "Read", ".wiki/gpu-ab-run.md", sid="s3") is None
    assert call(repo, "Bash", "cat deploy/gpu/x", sid="s3") is None        # paths do not match commands


def test_deprecated_or_invalid_triggers_never_fire(repo):
    concept(repo, "old", meta=GOOD_META + TRIGGERS + "status: deprecated\n")
    concept(repo, "bad", meta=GOOD_META + "triggers:\n  command: [lmcache]\n")
    assert call(repo, "Bash", "lmcache") is None


def test_the_cached_table_follows_concept_edits_and_survives_corruption(repo, tmp_path):
    p = concept(repo, "gpu-ab-run")
    assert call(repo, "Bash", "lmcache") is None
    p.write_text(p.read_text().replace("tags:", TRIGGERS + "tags:"))
    assert "gpu-ab-run" in call(repo, "Bash", "lmcache")
    for cache in (tmp_path / "state").rglob("triggers.json"):
        cache.write_text("{not json")
    assert "gpu-ab-run" in call(repo, "Bash", "lmcache", sid="s2")


def test_silent_without_a_bundle_a_session_or_valid_input(repo, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    concept(repo, "gpu-ab-run", meta=GOOD_META + TRIGGERS)
    for r in (hint(plain, {"session_id": "s", "cwd": str(plain), "tool_name": "Bash",
                           "tool_input": {"command": "lmcache"}}),
              hint(repo, {"cwd": str(repo), "tool_name": "Bash", "tool_input": {"command": "lmcache"}}),
              subprocess.run([sys.executable, str(HINT)], input="not json", capture_output=True, text=True)):
        assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_validate_rejects_a_malformed_triggers_key(repo):
    concept(repo, "good", meta=GOOD_META + TRIGGERS)
    for cid, t in (("shape", "triggers: [lmcache]\n"), ("kind", "triggers:\n  command: [lmcache]\n"),
                   ("empty", "triggers:\n  commands: [\"\"]\n"),
                   ("abs", "triggers:\n  paths: [\"/etc/**\"]\n")):
        concept(repo, cid, meta=GOOD_META + t)
    run(repo, "index")
    out = run(repo, "validate").stdout
    assert "ERROR good" not in out
    for cid in ("shape", "kind", "empty", "abs"):
        assert f"ERROR {cid}" in out, out


def test_triggers_round_trip_after_tags():
    meta = okf.parse_frontmatter(GOOD_META + TRIGGERS)
    dumped = okf.dump_frontmatter(meta)
    assert okf.parse_frontmatter(dumped) == meta
    assert dumped.index("tags:") < dumped.index("triggers:") < dumped.index("sources:")


def test_hooks_json_runs_the_hint_on_bash_and_the_file_tools():
    hooks = json.loads((Path(__file__).resolve().parents[1] / "hooks" / "hooks.json").read_text())
    entry = next(e for e in hooks["hooks"]["PreToolUse"] if "trigger-hint.py" in e["hooks"][0]["command"])
    assert set(entry["matcher"].split("|")) == {"Bash", "Read", "Edit", "Write", "MultiEdit"}
