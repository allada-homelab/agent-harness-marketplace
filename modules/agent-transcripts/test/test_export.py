import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent.parent / "skills/transcript-ingest"),
)
import transcripts as tr


# ------------------------------------------------------------- worktree guard


def test_worktree_guard_rejects_repo_dir(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(SystemExit):
        tr.assert_outside_worktree(tmp_path / "exports")


def test_worktree_guard_allows_plain_dir(tmp_path):
    tr.assert_outside_worktree(tmp_path / "new" / "deep")  # must not raise


# ------------------------------------------------------------ dest resolution


def test_resolve_dest_precedence(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".cache").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("AGENT_TRANSCRIPT_DIR", raising=False)
    assert tr.resolve_dest(None) == home / ".cache" / "agent-transcripts"

    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg))
    assert tr.resolve_dest(None) == xdg / "agent-transcripts"

    env_dest = tmp_path / "env"
    monkeypatch.setenv("AGENT_TRANSCRIPT_DIR", str(env_dest))
    assert tr.resolve_dest(None) == env_dest

    cli_dest = tmp_path / "cli"
    assert tr.resolve_dest(str(cli_dest)) == cli_dest


# ---------------------------------------------------------- docker discovery


INSPECT_PAYLOAD = json.dumps(
    [
        {
            "Name": "/dev-a",
            "Mounts": [
                {
                    "Type": "volume",
                    "Name": "claude-code-config-abc",
                    "Destination": "/root/.claude",
                }
            ],
        },
        {
            "Name": "/dev-b",
            "Mounts": [
                {"Type": "volume", "Name": "dsh-home-xyz", "Destination": "/root/.dsh"},
                {"Type": "bind", "Source": "/x", "Destination": "/workspaces/x"},
            ],
        },
    ]
)
VOLUME_LS = (
    "claude-code-config-abc\ndsh-home-xyz\ndeepseek-harness_deepseek-home\nother\n"
)


def _fake_docker(monkeypatch):
    def fake_run(cmd, **kw):
        out = {"ps": "id1\nid2\n", "inspect": INSPECT_PAYLOAD, "volume": VOLUME_LS}
        key = next(k for k in out if k in cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=out[key], stderr="")

    monkeypatch.setattr(tr.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(tr.subprocess, "run", fake_run)


def test_discover_claude_volumes(tmp_path, monkeypatch):
    config = tmp_path / "claude-config"
    (config / "projects").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    _fake_docker(monkeypatch)

    sources = tr.discover_claude()
    host = [s for s in sources if s["kind"] == "host"]
    assert [s["origin"] for s in host] == [str(config / "projects")]
    assert {s["name"] for s in sources if s["kind"] == "volume"} == {
        "claude-code-config-abc"
    }
    assert {s["harness"] for s in sources} == {"claude"}
    assert {s["subdir"] for s in sources} == {"projects"}


def test_discover_dsh_volumes(tmp_path, monkeypatch):
    dsh_home = tmp_path / "dsh-home"
    (dsh_home / "sessions").mkdir(parents=True)
    monkeypatch.setenv("DSH_HOME", str(dsh_home))
    _fake_docker(monkeypatch)

    sources = tr.discover_dsh()
    assert {s["name"] for s in sources if s["kind"] == "volume"} == {
        "dsh-home-xyz",  # container mount tier
        "deepseek-harness_deepseek-home",  # orphan name sweep
    }
    host = [s for s in sources if s["kind"] == "host"][0]
    assert host["origin"] == str(dsh_home / "sessions")
    assert host["skipped"] == [
        "attachments/",
        "spill/",
        "session.lock",
        "query.sqlite",
        "*.decompressed.jsonl",
    ]
    assert {s["subdir"] for s in sources} == {"sessions"}


# ------------------------------------------------------------- pi discovery


def _pi_env(monkeypatch, agent_dir):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)


def test_discover_pi_with_settings(tmp_path, monkeypatch):
    agent_dir = tmp_path / "agent"
    agent_dir.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (agent_dir / "settings.json").write_text(json.dumps({"sessionDir": str(elsewhere)}))
    _pi_env(monkeypatch, agent_dir)

    sources = tr.discover_pi()
    assert [(s["subdir"], s["origin"]) for s in sources] == [
        ("settings", str(elsewhere)),
        ("default", str(agent_dir / "sessions")),
    ]
    assert all(s["harness"] == "pi" and s["kind"] == "host" for s in sources)
    assert sources[0]["skipped"] == ["docker volumes (not scanned in v0.1)", "spill/"]


def test_discover_pi_without_settings(tmp_path, monkeypatch):
    agent_dir = tmp_path / "agent"
    agent_dir.mkdir()
    _pi_env(monkeypatch, agent_dir)

    sources = tr.discover_pi()
    assert [(s["subdir"], s["origin"]) for s in sources] == [
        ("default", str(agent_dir / "sessions"))
    ]


# ------------------------------------------------------------------- copying


def test_should_copy_skips_unchanged(tmp_path):
    dest = tmp_path / "a.jsonl"
    dest.write_bytes(b"x" * 10)
    st = dest.stat()
    assert tr.should_copy(10, int(st.st_mtime), dest) is False
    assert tr.should_copy(11, int(st.st_mtime), dest) is True


def test_safe_member_rejects_traversal():
    assert tr._is_safe_member("projects/slug/a.jsonl") is True
    assert tr._is_safe_member("../../etc/x.jsonl") is False


def _host_source(harness, origin, subdir):
    return {
        "harness": harness,
        "kind": "host",
        "name": "host",
        "origin": str(origin),
        "subdir": subdir,
        "skipped": [],
    }


def test_export_copies_tree_then_skips_unchanged(tmp_path, capsys):
    origin = tmp_path / "projects"
    (origin / "slug" / "sess").mkdir(parents=True)
    (origin / "slug" / "sess.jsonl").write_text('{"a": 1}\n')
    (origin / "slug" / "sess" / "subagents").mkdir()
    (origin / "slug" / "sess" / "subagents" / "sub.jsonl").write_text('{"b": 2}\n')
    dest = tmp_path / "cache"
    src = _host_source("claude", origin, "projects")

    manifest = tr.export_sources(dest, [src], dry_run=False)
    assert (dest / "raw/claude/host/projects/slug/sess.jsonl").read_text() == '{"a": 1}\n'
    assert (dest / "raw/claude/host/projects/slug/sess/subagents/sub.jsonl").exists()
    assert "copied=2" in capsys.readouterr().out
    entry = manifest["harnesses"]["claude"]["sources"][0]
    assert entry["files"] == 2
    assert entry["bytes"] == 18
    assert entry["newest_mtime"] > 0

    tr.export_sources(dest, [src], dry_run=False)
    assert "copied=0 unchanged=2" in capsys.readouterr().out


FAKE_DOCKER = """\
#!{python}
# `docker run --rm -v <name>:/v:ro alpine <command>`, with a directory as the volume.
import pathlib, sys, tarfile
volume, command = pathlib.Path({volumes!r}, sys.argv[4].split(":")[0]), sys.argv[6:]
with open({log!r}, "a") as log:
    log.write(command[0] + "\\n")
if not (volume / command[-1]).is_dir():
    sys.exit(1)
if command[0] == "sh":  # the image's `stat -c "%s %Y %n"`, which BSD stat lacks
    for f in sorted((volume / command[-1]).rglob("*")):
        if f.is_file():
            print(f.stat().st_size, int(f.stat().st_mtime), f.relative_to(volume))
else:
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
        tar.add(volume / command[-1], command[-1])
"""


def test_volume_export_streams_a_volume_only_when_a_file_in_it_changed(tmp_path, capsys):
    log, docker = tmp_path / "log", tmp_path / "docker"
    docker.write_text(FAKE_DOCKER.format(python=sys.executable, log=str(log),
                                         volumes=str(tmp_path)))
    docker.chmod(0o755)
    slug = tmp_path / "vol" / "projects" / "slug"
    slug.mkdir(parents=True)
    (slug / "a b.jsonl").write_text('{"a": 1}\n')
    dest = tmp_path / "cache"
    src = {"harness": "claude", "kind": "volume", "name": "vol", "origin": "volume-sweep",
           "subdir": "projects", "skipped": []}

    def export():
        log.write_text("")
        tr.export_sources(dest, [src], dry_run=False, docker=str(docker))
        return capsys.readouterr().out, log.read_text().split()

    out, commands = export()
    assert "copied=1 unchanged=0" in out and commands == ["sh", "tar"]
    out, commands = export()
    assert "copied=0 unchanged=1" in out and commands == ["sh"]

    (slug / "a b.jsonl").write_text('{"a": 1}\n{"b": 2}\n')
    (slug / "c.jsonl").write_text("{}\n")
    out, commands = export()
    assert "copied=2 unchanged=0" in out and commands == ["sh", "tar"]
    copy = dest / "raw/claude/vol/projects/slug/a b.jsonl"
    assert copy.read_text() == '{"a": 1}\n{"b": 2}\n'


def test_volume_without_the_subdirectory_still_warns(tmp_path, capsys):
    docker = tmp_path / "docker"
    docker.write_text(FAKE_DOCKER.format(python=sys.executable, log=str(tmp_path / "log"),
                                         volumes=str(tmp_path)))
    docker.chmod(0o755)
    (tmp_path / "empty").mkdir()
    src = {"harness": "claude", "kind": "volume", "name": "empty", "origin": "volume-sweep",
           "subdir": "projects", "skipped": []}

    tr.export_sources(tmp_path / "cache", [src], dry_run=False, docker=str(docker))
    captured = capsys.readouterr()
    assert "copied=0 unchanged=0" in captured.out
    assert "volume empty export failed (rc=1)" in captured.err


def test_pi_export_skips_spill(tmp_path, capsys):
    origin = tmp_path / "sessions"
    (origin / "spill").mkdir(parents=True)
    (origin / "spill" / "big.bin").write_text("payload")
    (origin / "a.jsonl").write_text("{}\n")
    dest = tmp_path / "cache"

    tr.export_sources(dest, [_host_source("pi", origin, "default")], dry_run=False)
    assert (dest / "raw/pi/host/default/a.jsonl").exists()
    assert not (dest / "raw/pi/host/default/spill").exists()
    assert "copied=1" in capsys.readouterr().out


def test_dsh_export_skips_side_files(tmp_path, capsys):
    origin = tmp_path / "sessions"
    (origin / "key" / "sid").mkdir(parents=True)
    (origin / "key" / "sid" / "session.jsonl.zstd").write_bytes(b"\x28\xb5\x2f\xfd")
    (origin / "key" / "sid" / "session.v3.jsonl.zstd").write_bytes(b"\x28\xb5\x2f\xfd")
    (origin / "key" / "sid" / "session.lock").write_text("locked")
    (origin / "key" / "sid" / "session.jsonl.decompressed.jsonl").write_text("{}\n")
    (origin / "query.sqlite").write_bytes(b"sqlite")
    dest = tmp_path / "cache"

    tr.export_sources(dest, [_host_source("dsh", origin, "sessions")], dry_run=False)
    base = dest / "raw/dsh/host/sessions/key/sid"
    assert (base / "session.jsonl.zstd").exists()
    assert (base / "session.v3.jsonl.zstd").exists()
    assert not (base / "session.lock").exists()
    assert not (base / "session.jsonl.decompressed.jsonl").exists()
    assert not (dest / "raw/dsh/host/sessions/query.sqlite").exists()
    assert "copied=2" in capsys.readouterr().out


def test_dry_run_writes_nothing(tmp_path):
    origin = tmp_path / "projects"
    origin.mkdir()
    (origin / "a.jsonl").write_text("{}\n")
    dest = tmp_path / "cache"

    tr.export_sources(dest, [_host_source("claude", origin, "projects")], dry_run=True)
    assert not dest.exists()


def test_manifest_merge_keeps_other_harnesses(tmp_path):
    claude_origin = tmp_path / "projects"
    claude_origin.mkdir()
    (claude_origin / "a.jsonl").write_text("{}\n")
    dsh_origin = tmp_path / "sessions"
    (dsh_origin / "key" / "sid").mkdir(parents=True)
    (dsh_origin / "key" / "sid" / "session.jsonl.zstd").write_bytes(b"\x28\xb5\x2f\xfd")
    dest = tmp_path / "cache"
    dest.mkdir()

    first = tr.export_sources(
        dest, [_host_source("claude", claude_origin, "projects")], dry_run=False
    )
    (dest / "manifest.json").write_text(json.dumps(first))

    second = tr.export_sources(
        dest, [_host_source("dsh", dsh_origin, "sessions")], dry_run=False
    )
    assert set(second["harnesses"]) == {"claude", "dsh"}
    assert second["harnesses"]["claude"]["sources"][0]["files"] == 1
    assert second["harnesses"]["dsh"]["sources"][0]["files"] == 1
    assert (dest / "raw/dsh/host/sessions/key/sid/session.jsonl.zstd").exists()


# ------------------------------------------------------------------ refresh


def _refresh_env(tmp_path, monkeypatch):
    """Claude has sessions; pi and dsh have none; docker is missing."""
    config = tmp_path / "claude-config"
    shutil.copytree(Path(__file__).parent / "fixtures" / "claude", config)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    _pi_env(monkeypatch, tmp_path / "pi-agent")
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh-home"))
    monkeypatch.setattr(tr.shutil, "which", lambda _: None)
    return tmp_path / "cache"


def test_refresh_exports_every_harness_then_ingests(tmp_path, monkeypatch, capsys):
    dest = _refresh_env(tmp_path, monkeypatch)

    assert tr.main(["refresh", "--dest", str(dest)]) == 0
    err = capsys.readouterr().err
    assert "no dsh transcript sources found" in err
    assert (dest / "raw/claude/host/projects/-tmp-proj/s1.jsonl").exists()
    manifest = json.loads((dest / "manifest.json").read_text())
    assert set(manifest["harnesses"]) == {"claude", "pi"}  # pi's default root is always listed
    conn = sqlite3.connect(dest / "transcripts.db")
    assert conn.execute(
        "SELECT count(*) FROM sessions WHERE harness = 'claude'"
    ).fetchone()[0] > 0
    conn.close()


def test_refresh_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    dest = _refresh_env(tmp_path, monkeypatch)

    assert tr.main(["refresh", "--dest", str(dest), "--dry-run"]) == 0
    assert "(dry run)" in capsys.readouterr().out
    assert not dest.exists()


# ------------------------------------------------------------ atomic copies


def _assert_complete_when_renamed(monkeypatch, expected: bytes) -> list:
    """Patch os.replace so each rename first checks the temp file is already whole."""
    renames = []
    real_replace = os.replace

    def checked_replace(src, dst):
        assert Path(src).read_bytes() == expected
        assert not Path(dst).exists()  # the final name appears only through the rename
        renames.append((Path(src).name, Path(dst).name))
        real_replace(src, dst)

    monkeypatch.setattr(tr.os, "replace", checked_replace)
    return renames


def test_host_export_renames_a_complete_temp_file_into_place(tmp_path, monkeypatch):
    origin = tmp_path / "projects"
    origin.mkdir()
    (origin / "a.jsonl").write_text('{"a": 1}\n')
    renames = _assert_complete_when_renamed(monkeypatch, b'{"a": 1}\n')

    tr.export_sources(tmp_path / "cache", [_host_source("claude", origin, "projects")], dry_run=False)

    assert renames == [(f"a.jsonl.{os.getpid()}.tmp", "a.jsonl")]


def test_volume_member_is_renamed_into_place_with_the_source_mtime(tmp_path, monkeypatch):
    dest = tmp_path / "raw/claude/vol/projects/a.jsonl"
    renames = _assert_complete_when_renamed(monkeypatch, b"payload")

    tr._write_member(dest, b"payload", 1700000000)

    assert renames == [(f"a.jsonl.{os.getpid()}.tmp", "a.jsonl")]
    assert int(dest.stat().st_mtime) == 1700000000


def test_host_export_preserves_the_source_mtime(tmp_path):
    origin = tmp_path / "projects"
    origin.mkdir()
    (origin / "a.jsonl").write_text("{}\n")
    os.utime(origin / "a.jsonl", (1700000000, 1700000000))
    dest = tmp_path / "cache"

    tr.export_sources(dest, [_host_source("claude", origin, "projects")], dry_run=False)

    assert int((dest / "raw/claude/host/projects/a.jsonl").stat().st_mtime) == 1700000000


def test_a_stale_export_temp_file_is_not_ingested(tmp_path):
    root = tmp_path / "cache"
    claude = root / "raw/claude/host/projects/-tmp-proj"
    claude.mkdir(parents=True)
    (claude / "s1.jsonl.4242.tmp").write_text("{}\n")
    dsh = root / "raw/dsh/host/sessions/--tmp-proj--/sid"
    dsh.mkdir(parents=True)
    (dsh / "session.v3.jsonl.zstd.4242.tmp").write_bytes(b"\x28\xb5\x2f\xfd")

    assert tr.iter_raw_files(root) == []


def test_claude_export_keeps_the_task_outputs_a_log_names(tmp_path, capsys, monkeypatch):
    tasks = tmp_path / "tmp/claude-1000/-proj/sess/tasks"
    tasks.mkdir(parents=True)
    (tasks / "small.output").write_text("rc=0\n")
    (tasks / "big.output").write_bytes(b"x" * (tr.TASK_OUTPUT_MAX + 10) + b"END")
    (tmp_path / "secret.output").write_text("not a task file")  # not under tasks/: ignored
    names = [tasks / "small.output", tasks / "big.output", tmp_path / "secret.output",
             tasks / "gone.output"]
    origin = tmp_path / "projects"
    (origin / "slug").mkdir(parents=True)
    (origin / "slug/sess.jsonl").write_text("".join(
        json.dumps({"type": "user", "message": {"content": f"<output-file>{p}</output-file>"}}) + "\n"
        for p in names))
    dest = tmp_path / "cache"

    tr.export_sources(dest, [_host_source("claude", origin, "projects")], dry_run=False)

    assert "task_outputs=2" in capsys.readouterr().out
    kept = dest / "task-outputs/sess"
    assert sorted(p.name for p in kept.iterdir()) == ["big.output", "small.output"]
    assert (kept / "small.output").read_text() == "rc=0\n"
    big = (kept / "big.output").read_bytes()
    assert big.startswith(b"[\xe2\x80\xa6 first 13 bytes cut") and big.endswith(b"END")
