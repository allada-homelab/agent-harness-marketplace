# local-workers

Explicitly requested delegation to a self-hosted LLM: a `pi-run` command and one skill. Claude Code
only.

| Part | What it does |
|---|---|
| `pi-run` (`bin/`, on the Bash `PATH`) | Hands one task to the pi agent, brief on stdin or as arguments; prints pi's final answer. Every run is a resumable session; options in `pi-run --help` |
| `delegate` (skill) | Loads when a request names pi or opts in to the local LLM ("run this on local", "use local subagents"). Triage (scale-out vs reason-out, size floor), hand-off vs orchestrate, brief templates, the artifact gate and failure recovery |

Nothing here ever falls back to an Anthropic model: a failed run exits non-zero. The
skill absorbs the retired `local-llm` plugin's doctrine; its `claude -p` transport and tiered agents
are gone, since pi-run reaches the same models with one tier (`large-default`).

## Requirements

- `pi` 1.4 or later on PATH, already configured, with the `llama-swap/large-default` model
  (`pi-run`'s default; `--model` overrides it).
- `bash` 3.2 or later: the one that macOS ships will do.
- `timeout`, and `flock` (util-linux) or `perl`, on PATH. macOS 27.2 has no `flock`
  but ships the other two; an older macOS without `timeout` gets it from Homebrew's `coreutils`.

## Behaviour worth knowing

- `pi-run` is `pi -p` with your normal pi config. Its exit status is pi's: text mode exits 1 when the
  run errored or the answer was truncated (pi 1.4 `dist/modes/print-mode.js`); `timeout` makes it 124.
- Sessions live in `${XDG_STATE_HOME:-~/.local/state}/pi-run/<id>/` (pi's session file plus the
  directory the run started in) and are pruned after 14 days. pi scopes sessions to a directory, so a
  follow-up from elsewhere would silently start blank; `pi-run` `cd`s back instead. To open one in the
  TUI: `cd "$(cat <dir>/cwd)" && pi --session-dir <dir> --continue`.
- A session runs one brief at a time (an flock(2) lock in its dir); a busy session refuses `--session` and
  `--fork` with exit 2.
- switchboard's hooks are switched off inside a run (`PI_HOOK_EXCLUDE_MODULES`): they registered each
  delegated run as a peer session and injected the roster, which derailed a forked follow-up.

## Development

```bash
# from the repo root: unit tests (a fake pi on PATH) run in bin/check.sh
uv run --with pytest pytest -q modules/local-workers/test
LW_LIVE_TESTS=1 uv run --with pytest pytest -q modules/local-workers/test/test_live.py
claude plugin validate modules/local-workers

# Behaviour evals. pi itself cannot run inside an eval (a Bash grant puts every command in a sandbox
# that cannot read the home directory, where pi and its config live), so no case grades pi's own
# answer, only whether `pi-run` was called.
cd modules/local-workers && claude plugin eval . --trust-plugin --allow-tools Bash --scaffold --ablation none
```
