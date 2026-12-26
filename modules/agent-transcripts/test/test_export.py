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

    sources = tr.discover(["claude"])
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

    sources = tr.discover(["dsh"])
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
# `docker run ... -v=<name>:/v/<name>:ro ... alpine sh -c <script> sh <name>/<subdir>...` over directories.
import json, pathlib, sys, tarfile, time
volumes, mode = pathlib.Path({volumes!r}), {mode!r}
mounts = [a[3:].split(":")[0] for a in sys.argv if a.startswith("-v=") and a.endswith(":ro")]
tops = sys.argv[sys.argv.index("-c") + 3:]
if mode == "hang":
    time.sleep(60)
for name in mounts:
    if not (volumes / name).is_dir():
        sys.exit(f"docker: Error response from daemon: error while mounting volume '/volumes/{{name}}/_data': failed")
rc = 0
for top in tops:
    if "locked" in top or "shut" in top:
        print(f"find: {{top}}{{'/slug' if 'locked' in top else ''}}: Permission denied", file=sys.stderr); rc = 1
    for f in sorted((volumes / top).rglob("*")):
        if f.is_file():
            print(f.stat().st_size, int(f.stat().st_mtime), f.relative_to(volumes))
if mode == "escape":
    print(f"5 5 {{tops[0]}}/../../../../outside.jsonl")
print(flush=True)
names = sys.stdin.read().split("\\n")[:-1]
with open({log!r}, "a") as log:
    log.write(json.dumps([mounts, names]) + "\\n")
if names:
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
        for name in names:
            if "unreadable" in name:
                print(f"tar: {{name}}: Permission denied", file=sys.stderr); rc = 1
            else:
                tar.add(volumes / name, name)
sys.exit(rc)
"""


@pytest.fixture
def volumes(tmp_path, capsys):
    """Export the directories under tmp_path/volumes as docker volumes; returns (stdout, stderr,
    what each container was given, the manifest)."""
    (tmp_path / "volumes").mkdir()

    def export(*names, harness="claude", dry_run=False, mode=""):
        log, docker = tmp_path / "log", tmp_path / "docker"
        log.write_text("")
        docker.write_text(FAKE_DOCKER.format(
            python=sys.executable, log=str(log), volumes=str(tmp_path / "volumes"), mode=mode))
        docker.chmod(0o755)
        subdir = {"claude": "projects", "dsh": "sessions"}[harness]
        manifest = tr.export_sources(
            tmp_path / "cache", [tr._source(harness, subdir, "volume-sweep", n, "volume") for n in names],
            dry_run, docker=str(docker))
        out, err = capsys.readouterr()
        return out, err, [json.loads(line) for line in log.read_text().splitlines()], manifest

    return export


def _put(root, name, text):
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)
    return root / name


def test_volumes_share_one_container_that_sends_only_changed_files(tmp_path, volumes):
    vol = tmp_path / "volumes"
    _put(vol, "one/projects/slug/a b.jsonl", '{"a": 1}\n')
    _put(vol, "two/projects/slug/b.jsonl", "{}\n")

    out, err, containers, _ = volumes("one", "two")
    assert out.count("copied=1 unchanged=0") == 2 and err == ""
    assert containers == [[["one", "two"], ["one/projects/slug/a b.jsonl", "two/projects/slug/b.jsonl"]]]
    out, _, containers, _ = volumes("one", "two")
    assert out.count("copied=0 unchanged=1") == 2 and containers == [[["one", "two"], []]]

    _put(vol, "one/projects/slug/a b.jsonl", '{"a": 1}\n{"b": 2}\n')
    _put(vol, "one/projects/slug/c.jsonl", "{}\n")
    out, _, containers, manifest = volumes("one", "two")
    assert "copied=2 unchanged=0" in out and "copied=0 unchanged=1" in out
    assert sorted(containers[0][1]) == ["one/projects/slug/a b.jsonl", "one/projects/slug/c.jsonl"]
    copy = tmp_path / "cache/raw/claude/one/projects/slug/a b.jsonl"
    assert copy.read_text() == '{"a": 1}\n{"b": 2}\n'
    assert int(copy.stat().st_mtime) == int((vol / "one/projects/slug/a b.jsonl").stat().st_mtime)
    row = manifest["harnesses"]["claude"]["sources"][0]
    assert (row["name"], row["files"], row["bytes"], manifest["failed"]) == ("one", 2, 21, 0)


def test_volume_without_the_subdirectory_is_quiet(tmp_path, volumes):
    (tmp_path / "volumes/empty").mkdir()
    out, err, _, manifest = volumes("empty")
    assert (out, err, manifest["harnesses"], manifest["failed"]) == ("", "", {}, 0)


def test_a_volume_that_cannot_be_mounted_is_reported_and_the_others_go_on(tmp_path, volumes):
    _put(tmp_path / "volumes", "good/projects/slug/a.jsonl", "{}\n")
    out, err, containers, manifest = volumes("broken", "good")
    assert "error while mounting volume '/volumes/broken/_data'" in err
    assert "claude/broken/projects <- volume-sweep copied=0 unchanged=0 failed=1" in out
    assert (tmp_path / "cache/raw/claude/good/projects/slug/a.jsonl").exists()
    assert len(containers) == 1 and manifest["failed"] == 1


def test_an_unreadable_volume_file_is_reported_and_the_others_go_on(tmp_path, volumes):
    _put(tmp_path / "volumes", "vol/projects/slug/unreadable.jsonl", "{}\n")
    _put(tmp_path / "volumes", "vol/projects/slug/z.jsonl", "{}\n")
    out, err, _, manifest = volumes("vol")
    assert "copied=1 unchanged=0 failed=1" in out and "Permission denied" in err
    assert manifest["failed"] == 1

    _put(tmp_path / "volumes", "locked/projects/a.jsonl", "{}\n")
    out, err, _, _ = volumes("locked")
    assert "copied=1 unchanged=0 failed=1" in out and "Permission denied" in err

    (tmp_path / "volumes/shut/projects").mkdir(parents=True)
    out, err, _, manifest = volumes("shut")
    assert "copied=0 unchanged=0 failed=1" in out and manifest["failed"] == 1


def test_a_volume_file_that_cannot_be_written_here_is_reported_and_the_others_go_on(tmp_path, volumes):
    for name in ("a", "b", "c"):
        _put(tmp_path / "volumes", f"vol/projects/{name}.jsonl", "{}\n")
    base = tmp_path / "cache/raw/claude/vol/projects"
    (base / "b.jsonl").mkdir(parents=True)  # in the way
    out, err, _, manifest = volumes("vol")
    assert "copied=2 unchanged=0 failed=1" in out and "Is a directory" in err
    assert (base / "c.jsonl").is_file() and manifest["failed"] == 1


def test_a_volume_cannot_name_a_file_outside_its_folder(tmp_path, volumes):
    _put(tmp_path / "volumes", "vol/projects/a.jsonl", "{}\n")
    _, _, containers, _ = volumes("vol", mode="escape")
    assert containers == [[["vol"], ["vol/projects/a.jsonl"]]]


def test_a_container_that_hangs_is_stopped(tmp_path, volumes, monkeypatch):
    monkeypatch.setattr(tr, "DOCKER_EXPORT_S", 0.3)
    _put(tmp_path / "volumes", "vol/projects/a.jsonl", "{}\n")
    _, err, _, manifest = volumes("vol", mode="hang")
    assert "error: docker volumes: exit -9" in err and manifest["failed"] == 1


def test_volume_dry_run_copies_nothing(tmp_path, volumes):
    _put(tmp_path / "volumes", "vol/sessions/k/s/session.v4.jsonl.zstd", "x")
    _put(tmp_path / "volumes", "vol/sessions/k/s/session.lock", "x")
    out, _, containers, _ = volumes("vol", harness="dsh", dry_run=True)
    assert "copied=1 unchanged=0 (dry run)" in out and containers == [[["vol"], []]]
    assert not (tmp_path / "cache").exists()


def test_a_volume_deleted_before_the_mount_is_not_listed(monkeypatch):
    """Mounting it would create it again."""
    _fake_docker(monkeypatch)
    monkeypatch.setitem(globals(), "VOLUME_LS", "deepseek-harness_deepseek-home\n")
    assert not [s for s in tr.discover(["claude"]) if s["kind"] == "volume"]


def test_a_docker_daemon_that_does_not_answer_leaves_the_host_sources(monkeypatch, capsys):
    def stuck(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])

    monkeypatch.setattr(tr.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(tr.subprocess, "run", stuck)
    assert not [s for s in tr.discover(["claude", "dsh"]) if s["kind"] == "volume"]
    assert "timed out after 60 seconds" in capsys.readouterr().err


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_one_bad_host_file_does_not_stop_the_export(tmp_path, capsys):
    origin = tmp_path / "projects"
    for name in ("a/1.jsonl", "b/2.jsonl", "c/3.jsonl", "d/4.jsonl"):
        _put(origin, name, "{}\n")
    (origin / "b/2.jsonl").chmod(0)
    (origin / "c").chmod(0)
    (origin / "link.jsonl").symlink_to(origin / "a/1.jsonl")
    (origin / "gone.jsonl").symlink_to(origin / "nowhere")
    (origin / "loop").symlink_to(origin)
    try:
        manifest = tr.export_sources(tmp_path / "cache", [_host_source("claude", origin, "projects")], False)
    finally:
        (origin / "c").chmod(0o755)
    out, err = capsys.readouterr()
    assert "copied=3 unchanged=0 failed=2" in out and err.count("Permission denied") == 2
    assert manifest["failed"] == 2
    base = tmp_path / "cache/raw/claude/host/projects"
    assert sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()) == [
        "a/1.jsonl", "d/4.jsonl", "link.jsonl"]


def test_a_failed_copy_leaves_no_temp_file(tmp_path, monkeypatch):
    _put(tmp_path, "projects/a.jsonl", "{}\n")

    def full_disk(src, dst):
        Path(dst).write_text("half")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(tr.shutil, "copy2", full_disk)
    manifest = tr.export_sources(tmp_path / "cache", [_host_source("claude", tmp_path / "projects", "projects")], False)
    assert manifest["failed"] == 1
    assert not [p for p in (tmp_path / "cache").rglob("*") if p.is_file()]


def test_a_log_is_put_in_place_after_its_side_files_and_task_outputs(tmp_path, monkeypatch):
    task = _put(tmp_path, "tmp/claude-1/-p/sess/tasks/t.output", "rc=0\n")
    _put(tmp_path, "projects/s/agent-a.jsonl", f"<output-file>{task}</output-file>\n")
    _put(tmp_path, "projects/s/agent-a.meta.json", "{}")
    renames, real = [], os.replace
    monkeypatch.setattr(tr.os, "replace", lambda a, b: (renames.append(Path(b).name), real(a, b)))
    tr.export_sources(tmp_path / "cache", [_host_source("claude", tmp_path / "projects", "projects")], False)
    assert renames == ["agent-a.meta.json", "t.output", "agent-a.jsonl"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_an_unreadable_task_output_does_not_keep_its_log_back(tmp_path):
    task = _put(tmp_path, "tmp/claude-1/-p/sess/tasks/t.output", "x")
    task.chmod(0)
    _put(tmp_path, "projects/a.jsonl", f"<output-file>{task}</output-file>\n")
    manifest = tr.export_sources(tmp_path / "cache", [_host_source("claude", tmp_path / "projects", "projects")], False)
    assert manifest["failed"] == 0 and (tmp_path / "cache/raw/claude/host/projects/a.jsonl").exists()


def test_refresh_ingests_even_when_a_file_cannot_be_exported(tmp_path, monkeypatch, capsys):
    dest = _refresh_env(tmp_path, monkeypatch)
    bad = _put(tmp_path, "claude-config/projects/-tmp-proj/zz.jsonl", "{}\n")
    bad.chmod(0)
    if os.access(bad, os.R_OK):
        pytest.skip("root reads everything")
    assert tr.main(["refresh", "--dest", str(dest)]) == 0
    assert "Permission denied" in capsys.readouterr().err
    assert (dest / "transcripts.db").exists()
    assert tr.main(["export", "claude", "--dest", str(dest)]) == 1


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
