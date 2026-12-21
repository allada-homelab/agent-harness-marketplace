# Export: where each harness's transcripts come from

`refresh` runs this export for each harness. To run one harness alone, from the skill
directory: `uv run --script ./transcripts.py export claude|pi|dsh [--dry-run] [--json]
[--dest DIR]` (`--json` also prints the manifest). A missing or failing docker leaves that
harness with its host source only.

## Discovery

**claude** (three tiers, deduped by volume name)

1. Host: the `projects/` directory under the Claude Code config directory
   (`$CLAUDE_CONFIG_DIR` when set, else the `.claude` directory in the user's home). The
   whole tree is copied, including per-session `subagents/` and `tool-results/`.
2. Container mounts: `docker ps -a` then `docker inspect`, taking any volume mount whose
   destination ends in `/.claude` (running or stopped containers, any volume name).
3. Name-pattern sweep: orphaned volumes matching `claude-code-config-*` or `*-claude-*`,
   for containers that were already deleted.

**pi** (two host roots)

1. Settings root: `$PI_CODING_AGENT_SESSION_DIR` when set, else the `sessionDir` value in
   `settings.json` inside pi's agent directory (`$PI_CODING_AGENT_DIR` when set, else the
   `.pi/agent` directory in the user's home). Skipped when neither names a directory.
2. Default root: the `sessions/` directory inside pi's agent directory. Always exported,
   unless it is the same directory as the settings root.

The two roots land under different tags (`settings` and `default`), so their files never
collide. Flat and per-cwd-slug layouts are both copied as found. Docker volumes are not
scanned for pi; the manifest records that as skipped.

**dsh** (three tiers, deduped by volume name)

1. Host: the `sessions/` directory under dsh's home (`$DSH_HOME` when set, else the `.dsh`
   directory in the user's home).
2. Container mounts: as for claude, with a destination ending in `/.dsh`.
3. Name-pattern sweep: orphaned volumes whose name contains `deepseek`.

dsh files stay zstd-compressed exactly as dsh wrote them; ingest decodes them.

## Output layout

```
raw/claude/host/projects/<slug>/<session>.jsonl
raw/claude/host/projects/<slug>/<session>/subagents/*.jsonl
raw/claude/host/projects/<slug>/<session>/tool-results/*.txt
raw/claude/<volume-name>/projects/<slug>/<session>.jsonl
raw/pi/host/settings/<ts>_<uuid>.jsonl
raw/pi/host/default/<ts>_<uuid>.jsonl
raw/dsh/host/sessions/<cwd-key>/<session-id>/session.jsonl.zstd
raw/dsh/<volume-name>/sessions/<cwd-key>/<session-id>/session.jsonl.zstd
task-outputs/<session>/<task>.output
manifest.json
```

`task-outputs/` holds Claude background-task output. Claude writes it under its temp
directory (`…/<session>/tasks/<task>.output`), which a reboot or tmp cleanup deletes, and the
transcript keeps only the notification naming it. When a host log is copied, export copies
each output file the log names while it still exists, keeping the last 64 KiB. An agent
task's output file is a symlink to its subagent log, which is exported anyway, so symlinks
are skipped; dev-container sessions' outputs are not reachable from the host.

Skipped at copy time: pi's `spill/`; dsh's `attachments/`, `spill/`, `session.lock`,
`query.sqlite` and `*.decompressed.jsonl`.

## manifest.json

Each export merges its harness's rows and leaves the other harnesses' entries untouched:

```json
{
  "exported_at": "<iso8601 UTC>",
  "harnesses": {
    "<claude|pi|dsh>": {"sources": [
      {"name": "host|<volume-name>", "kind": "host|volume", "origin": "...",
       "subdir": "projects|settings|default|sessions",
       "files": 0, "bytes": 0, "newest_mtime": 0, "skipped": []}
    ]}
  }
}
```

`newest_mtime` is in integer epoch seconds.
