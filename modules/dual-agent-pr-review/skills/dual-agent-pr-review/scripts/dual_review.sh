#!/usr/bin/env bash
# Orchestrates two independent CLI code reviewers over one PR snapshot: Claude
# Code and a peer — Codex, a second Claude (Sonnet) or Antigravity (agy).
# Deterministic plumbing only — all judgment (pairing findings, deciding
# consensus) belongs to the calling agent.
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODULE_VERSION="$(jq -r '.version // "unknown"' "$SKILL_DIR/../../package.json" 2>/dev/null || echo unknown)"
# The user's settings: PEER, RUNS, WORKTREES and <reviewer>_MODEL and _EFFORT. An empty PEER:
# prepare picks one (choose_peer) and writes it to the run dir's config.env, which the later commands read.
SETTINGS="$(python3 -B "$SKILL_DIR/scripts/settings.py")" || exit 1
eval "$SETTINGS"
RUNS_ROOT="$RUNS" WORKTREE_ROOT="$WORKTREES"
# A Codex account runs out within days when it reads every PR. So by default it reads
# only the first review of a PR of this many changed lines, and only while its 5-hour
# window has room for one more run (about this many percent) and its week is below this.
CODEX_MIN_LINES=300 CODEX_RUN_PERCENT=6 CODEX_WEEK_MAX=80

die() { echo "ERROR: $*" >&2; exit 1; }
info() { echo "  $*" >&2; }
check_peer() { [[ "$PEER" == codex || "$PEER" == agy || "$PEER" == sonnet ]] || die "peer must be codex, agy or sonnet, got: $PEER"; }
# True when a *_failure_cause line says the peer's account is out of credits or quota.
peer_out_of_credits() { [[ "$1" == "$PEER account is out of "* ]]; }

# `timeout SECONDS cmd...`, portably.
#
# macOS ships neither GNU `timeout` nor `gtimeout` unless coreutils is
# installed, so without this every agent launch dies instantly with
# "timeout: command not found" — a round that reads as an agent failure but
# never started one. Prefer the real binaries; emulate otherwise, reporting 124
# on expiry so the caller's "failed (exit N)" line is the same either way.
run_with_timeout() {
  local secs="$1"; shift
  if command -v timeout >/dev/null 2>&1; then timeout "$secs" "$@"; return $?; fi
  if command -v gtimeout >/dev/null 2>&1; then gtimeout "$secs" "$@"; return $?; fi

  # No timeout binary anywhere: emulate one. The template is not optional —
  # BSD mktemp (i.e. macOS, the platform this fallback exists for) rejects a
  # bare `mktemp`. If even that fails we cannot track expiry, so run unbounded
  # rather than not at all.
  local expired
  expired="$(mktemp "${TMPDIR:-/tmp}/dual-review-timeout.XXXXXX" 2>/dev/null)" \
    || { "$@"; return $?; }

  # Job control puts the command in its OWN process group, so the watchdog can
  # signal the whole tree. This is load-bearing: without it the job shares THIS
  # shell's group, and a group-directed kill would take down the review run
  # itself. An agent launch spawns tool subprocesses, and GNU timeout kills the
  # group too (that is what --foreground opts out of), so signalling only the
  # top-level PID leaves those children running past the deadline — measured.
  local had_monitor=0; case "$-" in *m*) had_monitor=1 ;; esac
  set -m
  "$@" &
  local job=$!
  [[ $had_monitor -eq 1 ]] || set +m

  (
    sleep "$secs"
    # Record expiry BEFORE signalling. `wait` can return the instant TERM
    # lands, so inferring expiry afterwards from the watchdog still being
    # alive is a race that reports the job's 143 instead of timeout's 124.
    printf 1 > "$expired"
    # The group first; the bare PID only if the job never became a leader.
    kill -TERM -"$job" 2>/dev/null || kill -TERM "$job" 2>/dev/null
  ) &
  local killer=$!

  local rc=0
  wait "$job" 2>/dev/null || rc=$?
  [[ -s "$expired" ]] && rc=124
  kill -TERM "$killer" 2>/dev/null
  wait "$killer" 2>/dev/null || true
  rm -f "$expired"
  return "$rc"
}

# ── codex is frequently not on PATH; the Cursor ChatGPT extension ships a real one
resolve_codex() {
  if [[ -n "${CODEX_BIN:-}" ]]; then echo "$CODEX_BIN"; return; fi
  if command -v codex >/dev/null 2>&1; then command -v codex; return; fi
  local found
  found=$(ls -d "$HOME"/.cursor-server/extensions/openai.chatgpt-*/bin/*/codex \
                "$HOME"/.vscode-server/extensions/openai.chatgpt-*/bin/*/codex 2>/dev/null \
          | sort -V | tail -1) || true
  [[ -n "$found" && -x "$found" ]] || die "codex CLI not found. Install it with: npm i -g @openai/codex, then run: codex login, or use --peer sonnet"
  echo "$found"
}

# Codex sandboxes every shell call. On Linux the only backend is bubblewrap
# (codex 0.162 dropped landlock, and features.use_legacy_landlock now panics
# with "filesystem-restricted execution requires bubblewrap"), which needs an
# unprivileged user namespace that container seccomp profiles deny. Codex then
# fails every shell command while still answering — a review with no file reads
# behind it. Probe codex itself, forced read-only. Where the sandbox cannot start
# INSIDE A CONTAINER, codex runs with --sandbox danger-full-access: the dev
# containers get no seccomp change, so the container itself is the boundary —
# codex then runs the PR's checkout with that container's credentials and
# network, which preflight says out loud. On a host there is no such boundary,
# so preflight fails instead. macOS uses Seatbelt and needs no probe.
in_container() {
  [[ -f /.dockerenv || -f /run/.containerenv || -n "${REMOTE_CONTAINERS:-}${REMOTE_CONTAINERS_IPC:-}${CODESPACES:-}" ]]
}
codex_sandbox_works() {
  [[ "$(uname -s)" == Linux ]] || return 0
  run_with_timeout 60 "$(resolve_codex)" sandbox --disable use_legacy_landlock \
    -c 'sandbox_mode="read-only"' -- true >/dev/null 2>&1
}
# Prints the --sandbox value to run codex with; dies where no safe answer exists.
codex_sandbox_mode() {
  if codex_sandbox_works; then echo read-only
  elif in_container; then echo danger-full-access
  else die "codex cannot start its sandbox here: bubblewrap needs an unprivileged user namespace, and this host denies it (on Ubuntu 24.04 load the bwrap-userns-restrict AppArmor profile). Not falling back to danger-full-access outside a container: codex would run the PR's code with your credentials."
  fi
}

resolve_agy() {
  if [[ -n "${AGY_BIN:-}" ]]; then echo "$AGY_BIN"; return; fi
  command -v agy 2>/dev/null || die "agy CLI not found on PATH. Install the Antigravity CLI or set AGY_BIN."
}

require_tools() {
  command -v claude >/dev/null 2>&1 || die "claude CLI not found on PATH."
  command -v gh  >/dev/null 2>&1 || die "gh CLI not found on PATH."
  command -v jq  >/dev/null 2>&1 || die "jq not found on PATH."
  gh auth status >/dev/null 2>&1 || die "gh is not authenticated. Run: gh auth login"
}
require_peer() {
  check_peer
  if [[ $PEER == agy ]]; then resolve_agy >/dev/null; fi
  if [[ $PEER == codex ]]; then
    local codex_bin; codex_bin=$(resolve_codex) || exit 1
    "$codex_bin" login status >/dev/null 2>&1 \
      || die "codex ($codex_bin) is not logged in. Run: $codex_bin login, or use --peer sonnet"
    codex_sandbox_mode >/dev/null
  fi
}

# What confines this peer to reading, said before every run: where nothing does, the
# user has to know.
sandbox_note() {
  case "$PEER" in
    agy) echo "NONE — agy runs with --dangerously-skip-permissions and no --sandbox, so the PR's checkout runs with your credentials, network and agy's user MCP servers" ;;
    sonnet) echo "Claude's read-only allow-list, as for the first reviewer" ;;
    *) if [[ "$(uname -s)" != Linux ]]; then echo "seatbelt (macOS, read-only)"
      elif [[ "$(codex_sandbox_mode)" == read-only ]]; then echo "bubblewrap (read-only probe passed)"
      else echo "NONE — bubblewrap cannot start in this container, so codex runs danger-full-access; the container is the only boundary (its credentials and network are reachable from the PR's checkout)"; fi ;;
  esac
}

# Asks codex's own app-server how full the account's windows are: no model call, about a
# second. Prints them on one line. Returns 0 when there is room for a run, 1 when there
# is none, and 2 when nothing says so (no codex, an API-key login, no network, no answer
# in 10 s).
codex_room() {
  local bin out line
  bin=$(resolve_codex 2>/dev/null) && out=$(mktemp "${TMPDIR:-/tmp}/dual-review-limits.XXXXXX") || return 2
  # The server ends when its stdin closes, so stdin stays open until the answer is in; a
  # server that ends without one leaves the last line instead.
  {
    printf '%s\n' '{"id":1,"method":"initialize","params":{"clientInfo":{"name":"dual-review","version":"1"}}}' \
      '{"method":"initialized"}' '{"id":2,"method":"account/rateLimits/read"}'
    until grep -q '"id":2' "$out"; do sleep 0.2; done
  } | { run_with_timeout 10 "$bin" app-server 2>/dev/null || true; echo '{"id":2}'; } > "$out" || true
  line=$(jq -rR --argjson run "$CODEX_RUN_PERCENT" --argjson max "$CODEX_WEEK_MAX" '
    def say($name): if . then "\($name) \(.usedPercent)% used"
      + (if .resetsAt then ", resets \(.resetsAt | strflocaltime("%b %d %H:%M"))" else "" end) else empty end;
    fromjson? | select(.id == 2) | .result // empty
    | ([.rateLimits.primary, .rateLimits.secondary] | map(values)) as $windows
    | ($windows | map(select(.windowDurationMins < 1440)) | .[0]) as $hours
    | ($windows | map(select(.windowDurationMins >= 1440)) | .[0]) as $week
    | select($hours or $week)
    | (if .ordinaryUsageAllowed == false or ($hours.usedPercent // 0) + $run > 100
         or ($week.usedPercent // 0) >= $max then "full " else "room " end)
      + ([($hours | say("5 hours")), ($week | say("week"))] | join("; "))' "$out" 2>/dev/null) || line=""
  rm -f "$out"
  [[ -n "$line" ]] || return 2
  echo "${line#* }"
  [[ "$line" == room* ]]
}

# The peer when the user named none. Sets PEER and PEER_WHY, which every report repeats.
# An unreadable limit picks Codex: a run its account then refuses falls back to Sonnet.
# A codex that cannot run here stops a review only when the user named it.
choose_peer() {
  local lines="$1" earlier="$2" meta="$3" limit why rc=0
  PEER=sonnet
  why=$( (PEER=codex; require_peer) 2>&1 ) || {
    why="${why#ERROR: }"
    PEER_WHY="Codex cannot run here: ${why%, or use --peer sonnet}. So two Claude models review, which is weaker evidence than two model families"; return; }
  if [[ -n "$earlier" ]]; then PEER_WHY="Codex reads only the first review of a PR"; return; fi
  if (( lines < CODEX_MIN_LINES )); then PEER_WHY="$lines changed lines, and Codex reads PRs from $CODEX_MIN_LINES"; return; fi
  # A big PR is read in parts, by a pair of reviewers each.
  CODEX_RUN_PERCENT=$((CODEX_RUN_PERCENT * $(python3 -B "$SKILL_DIR/scripts/areas.py" <<<"$meta")))
  limit=$(codex_room) || rc=$?
  if [[ $rc -eq 1 ]]; then PEER_WHY="the Codex limit has no room: $limit"; return; fi
  PEER=codex PEER_WHY="first review of $lines changed lines; Codex limit: ${limit:-could not be read}"
}

out_of_time() { echo "timed out after ${AGENT_TIMEOUT:-?}s — a run keeps its limit, so start the review again with a longer --timeout or a narrower --task"; }

# Names why a codex round failed, from its own output. Every cause listed here
# reached the old status line as "read no files" or "exit ?", and each one has a
# different remedy, so the orchestrator should not have to grep the log for it.
codex_failure_cause() {
  local dir="$1"
  if [[ "$(cat "$dir/codex.exit" 2>/dev/null)" == 124 ]]; then
    echo "codex $(out_of_time)"; return
  fi
  # Only codex's own error lines (`ERROR:` / `<ts> ERROR <target>:` / a panic):
  # the log also carries command output, and a PR whose code says
  # `HTTPError("401 Unauthorized")` must not read as an auth failure.
  local errs
  errs=$(cat "$dir/codex.log" "$dir/codex.stdout" 2>/dev/null | grep -E '(^|[[:space:]])ERROR[: ]|panicked at' || true)
  if grep -qiE 'out of credits|insufficient_quota|quota exceeded|usage limit' <<<"$errs"; then
    echo "codex account is out of credits/quota — refill it"; return
  fi
  if grep -qiE '401 Unauthorized|not logged in|please (log|sign) in' <<<"$errs"; then
    echo "codex is not logged in (401) — run 'codex login', then \`dual-review next\`"; return
  fi
  # A sandbox that cannot start fails each command, not codex itself; the clearest
  # trace is codex's own final answer, echoed into the log as a {"summary": line.
  local answer
  answer=$( { grep -h '^{"summary"' "$dir/codex.log" "$dir/codex.stdout"; cat "$dir/codex.raw.json"; } 2>/dev/null || true)
  if grep -qiE 'bubblewrap|use_legacy_landlock|panicked' <<<"$errs" \
     || grep -qiE 'requires bubblewrap|bubblewrap.*(unavailable|not available)' <<<"$answer"; then
    echo "codex could not start its sandbox (bubblewrap); see codex.log"; return
  fi
  # When it gave up by itself, its last word says why: a model that the account has not, for one.
  if [[ "$(cat "$dir/codex.exit" 2>/dev/null)" != 0 ]]; then
    errs=$(grep '^ERROR: ' <<<"$errs" | tail -1) || true
    [[ -z "$errs" ]] || echo "codex says ${errs:0:300}"
  fi
}

# A lower bound on successful codex commands that did more than read the run dir.
# A command that only touched $RUN_DIR (diff.patch, pr.json) read the diff, not
# the code: a run whose worktree reads were all denied once passed on four of
# those. Codex logs parallel calls as a batch — every `exec` header first, then
# the results in completion order with no header — so a result cannot be tied
# to its command; per batch, successes beyond the run-dir commands must have
# read the worktree. One command can do both (`sed … src/a.py; rg … $RUN_DIR/diff.patch`):
# it counts as a worktree read when a part of it that runs a reading command names a
# file outside the run dir, unless its batch shows a failed read. `exited 1` is a
# success when it printed something: a last `rg` without a match ends a command that
# read files. What codex says after a result is not that result's output.
codex_worktree_execs() {
  local log="$1" run_dir="$2"
  [[ -f "$log" ]] || { echo 0; return; }
  awk -v rd="$run_dir" '
    function names_code(c,   parts, i, k, in_rd) {
      sub(/ in \/[^\n]*\n*$/, "", c); sub(/^[^ ]*sh -lc /, "", c); gsub(/[0-9&]*> *\/dev\/null/, "", c)
      k = split(c, parts, /&&|\|\||;|\n/)
      for (i = 1; i <= k; i++) {
        if (parts[i] ~ /^[ "\047({]*cd /) { in_rd = index(parts[i], rd); continue }
        if (in_rd || index(parts[i], rd) || parts[i] ~ /diff\.patch|pr\.json|changed_files\.txt/) continue
        if (parts[i] !~ /^[ "\047({]*((do|then) )?(cat|sed|nl|head|tail|rg|grep|ls|find|git|awk|wc) /) continue
        if (parts[i] ~ /[A-Za-z0-9_.-]\/|[A-Za-z0-9_-]\.[a-z]/) return 1
      }
      return 0
    }
    function close_hdr() { if (have) { if (index(cmd, rd)) { if (names_code(cmd)) both++; else hrd++ }; have = 0; cmd = "" } }
    function close_res() { if (res == "ok" || (res == "exit1" && printed && !denied)) s++; if (denied) bad = 1; res = ""; printed = denied = 0 }
    function close_batch() { close_res(); close_hdr(); if (bad) hrd += both; if (s > hrd) n += s - hrd; s = hrd = both = bad = 0 }
    /^exec$/ { if (state == "hdr") close_hdr(); else close_batch(); have = 1; cmd = ""; state = "hdr"; next }
    /^ succeeded in / { close_res(); close_hdr(); res = "ok"; state = "res"; next }
    /^ (exited|failed|declined)/ { close_res(); close_hdr(); if (/^ exited 1 in /) res = "exit1"; state = "res"; next }
    state == "hdr" && have { cmd = cmd $0 "\n" }
    state == "res" && /^(codex|user|tokens used|\{"summary".*)$/ { state = "said" }
    state == "res" && /[^ ]/ { printed = 1; if (/^[^ ]+: .*(Operation not permitted|Permission denied|No such file or directory)/) denied = 1 }
    END { close_batch(); print n + 0 }' "$log"
}

# agy's stream-json logs every tool step with its parameters and, for shell
# commands, the exit code; reads that touched only $RUN_DIR do not count.
agy_worktree_execs() {
  local stream="$1" run_dir="$2"
  [[ -f "$stream" ]] || { echo 0; return; }
  jq -r --arg rd "$run_dir" '
    select(.event == "step_update") | .step_update
    | select(.state == "DONE" and .step_type == "tool")
    | select(.tool_name | IN("read_file", "view_file", "grep_search", "list_dir", "find_by_name", "run_command"))
    | select(.tool_name != "run_command" or ((.tool_info.output // "") | startswith("Command exited with code 0")))
    | select(.tool_info.parameters | tostring | contains($rd) | not)
    | .step_index' "$stream" 2>/dev/null | sort -u | wc -l | tr -d ' '
}

# agy's stderr carries only its own errors (command output is in the stream),
# so it is safe to grep; the stream's result event carries the turn's status.
agy_failure_cause() {
  local dir="$1"
  if [[ "$(cat "$dir/agy.exit" 2>/dev/null)" == 124 ]]; then
    echo "agy $(out_of_time)"; return
  fi
  if grep -qiE 'quota|RESOURCE_EXHAUSTED|rate limit' "$dir/agy.log" 2>/dev/null; then
    echo "agy account is out of quota (see 'agy usage') — wait or refill"; return
  fi
  if grep -qiE 'not logged in|unauthenticated|401|agy login' "$dir/agy.log" 2>/dev/null; then
    echo "agy is not logged in — run 'agy login', then \`dual-review next\`"; return
  fi
  local status
  status=$(jq -r 'select(.event == "result") | .result.status' "$dir/agy.stream.jsonl" 2>/dev/null | tail -1)
  [[ -z "$status" || "$status" == SUCCESS ]] || echo "agy ended its turn with status $status; see agy.log"
}

peer_worktree_execs() {
  if [[ $PEER == agy ]]; then agy_worktree_execs "$1/agy.stream.jsonl" "$2"
  else codex_worktree_execs "$1/codex.log" "$2"; fi
}

# ── preflight ────────────────────────────────────────────────────────────────
cmd_preflight() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --peer) PEER="$2"; shift 2 ;;
      *) die "unknown flag: $1" ;;
    esac
  done
  require_tools
  echo "skill  : dual-agent-pr-review $MODULE_VERSION ($SKILL_DIR)"
  echo "claude : $(command -v claude) ($(claude --version 2>/dev/null | head -1))"
  echo "gh     : authenticated"
  echo "runs   : $RUNS_ROOT"
  if [[ -z "$PEER" ]]; then
    echo "peer   : prepare picks it — codex for the first review of a PR of $CODEX_MIN_LINES or more changed lines while its limit has room, else sonnet"
    return
  fi
  require_peer
  echo "peer   : $PEER"
  echo "sandbox: $(sandbox_note)"
  if [[ $PEER == sonnet ]]; then return; fi
  local peer_bin; peer_bin=$(resolve_"$PEER")
  echo "$PEER  : $peer_bin ($("$peer_bin" --version 2>/dev/null | head -1))"
  if [[ $PEER == codex ]]; then
    local limit rc=0; limit=$(codex_room) || rc=$?
    [[ $rc -ne 1 ]] || limit="no room ($limit); a round it refuses runs as $SONNET_MODEL/$SONNET_EFFORT"
    echo "codex limit : ${limit:-could not be read}"
    return
  fi
  # agy has no free way to ask: an exhausted account still reports logged in, then fails
  # every round. One tiny call settles it.
  local probe_dir probe_rc=0 answer probe_note=answered
  probe_dir=$(mktemp -d "${TMPDIR:-/tmp}/dual-review-probe.XXXXXX")
  ( cd "$probe_dir" && run_with_timeout 120 "$peer_bin" -p "Reply with the single word OK." --model "$AGY_MODEL" \
      --dangerously-skip-permissions --disable-slash-commands --output-format stream-json \
      </dev/null >agy.stream.jsonl 2>agy.log ) || probe_rc=$?
  echo "$probe_rc" > "$probe_dir/agy.exit"
  answer=$(jq -r 'select(.event == "result") | .result.response' "$probe_dir/agy.stream.jsonl" 2>/dev/null || true)
  if [[ $probe_rc -ne 0 ]] || ! grep -qi ok <<<"$answer"; then
    local cause; cause=$(AGENT_TIMEOUT=120 agy_failure_cause "$probe_dir")
    [[ -n "$cause" ]] || cause="cause unknown; its log follows: $(tail -5 "$probe_dir/agy.log" 2>/dev/null)"
    rm -rf "$probe_dir"
    peer_out_of_credits "$cause" || die "agy could not answer a one-line probe (exit $probe_rc): $cause"
    probe_note="$cause; until then each round runs the peer as $SONNET_MODEL/$SONNET_EFFORT"
  fi
  rm -rf "$probe_dir"
  echo "agy probe : $probe_note"
}

# ── existing PR discussion ───────────────────────────────────────────────────
# One GraphQL call gets inline threads with their resolved/outdated state, which
# REST does not expose and which decides whether a comment is still live. GitHub
# refuses this call at times with quota left, so it is tried three times; after
# that it returns 1 with the last error in <out>.err. GitHub also gives the user their own
# unsent draft here. Nobody else has seen it and `finish` may replace it, so it is no comment.
fetch_pr_comments() {
  local owner="$1" repo="$2" num="$3" out="$4"
  local raw pause
  for pause in 5 15 0; do
    raw=$(gh api graphql -F owner="$owner" -F repo="$repo" -F num="$num" -f query='
    query($owner:String!,$repo:String!,$num:Int!){
      repository(owner:$owner,name:$repo){
        pullRequest(number:$num){
          reviewThreads(first:100){ nodes{
            isResolved isOutdated path line originalLine
            comments(first:50){ nodes{ databaseId author{login} body url createdAt diffHunk state } } } }
          reviews(first:100){ nodes{ author{login __typename} body url createdAt state } }
          comments(first:100){ nodes{ author{login __typename} body url createdAt } } } } }' 2>"$out.err") && break
    raw=""; sleep "$pause"
  done
  [[ -n "$raw" ]] || return 1

  jq '
    def person: (.author.login // "unknown");
    def sent: map(select(.state != "PENDING"));
    # A bot comment on the whole PR that names no source file reports a state (coverage, an
    # owner, a ticket, "no findings"). It claims nothing about the code, so it is left out.
    def status: .author.__typename == "Bot" and (.body | gsub("<!--[\\s\\S]*?-->"; "")
      | test("[\\w/.-]+\\.(py|tsx?|jsx?|go|sql|ya?ml|sh|md|json|tf|rb|java|kt|rs|css|html|graphql|toml)\\b") | not);
    [ ( .data.repository.pullRequest.reviewThreads.nodes[] | . as $t
        | ($t.comments.nodes | sent) as $said | $said[0] | select(. != null)
        | { kind: "inline", author: person, path: $t.path, comment_id: .databaseId,
            line: ($t.line // $t.originalLine),
            resolved: $t.isResolved, outdated: $t.isOutdated,
            url: .url, created_at: .createdAt, body: .body,
            diff_hunk: (.diffHunk // ""),
            replies: [ $said[1:][] | { author: person, body: .body } ] } )
    , ( .data.repository.pullRequest.reviews.nodes | sent[] | select((.body // "") != "" and (status | not))
        | { kind: ("review(" + (.state|ascii_downcase) + ")"), author: person,
            path: null, line: null, resolved: false, outdated: false,
            url: .url, created_at: .createdAt, body: .body, diff_hunk: "", replies: [] } )
    , ( .data.repository.pullRequest.comments.nodes[] | select(status | not)
        | { kind: "conversation", author: person, path: null, line: null,
            resolved: false, outdated: false,
            url: .url, created_at: .createdAt, body: .body, diff_hunk: "", replies: [] } )
    ] | sort_by(.created_at)
      | to_entries | map(.value + { id: ("PC-" + ((.key + 1) | tostring)) })
  ' <<<"$raw" > "$out"
}

render_pr_comments() {
  jq -r '
    if length == 0 then "No existing comments on this PR."
    else ( .[] |
      "### \(.id) — \(.author) · \(.kind)"
      + (if .path then " · \(.path):\(.line // 0)" else "" end)
      + (if .resolved then " · RESOLVED" else "" end)
      + (if .outdated then " · OUTDATED (written against an older commit)" else "" end)
      + (if .comment_id then " · reply-to id \(.comment_id)" else "" end)
      + "\n\(.url)\n\n\(.body)\n"
      + (if (.diff_hunk | length) > 0 then "\nCommented on this hunk:\n```diff\n\(.diff_hunk)\n```\n" else "" end)
      + (if (.replies | length) > 0 then "\nReplies:\n" + ([.replies[] | "- **\(.author)**: \(.body)"] | join("\n")) + "\n" else "" end)
      + "\n---\n" )
    end' "$1"
}

# Writes comments.json/.md and the live subset: a full dump runs to six figures of
# characters on an active PR, and the unresolved, current threads are what an
# assessment round normally needs. When GitHub refuses, this prints its answer to
# stderr and returns 1; what an earlier call read stays, and without one there is no
# comments.json and both .md files say so.
read_pr_comments() {
  local owner_repo="$1" num="$2" run_dir="$3" rc=0
  if fetch_pr_comments "${owner_repo%%/*}" "${owner_repo##*/}" "$num" "$run_dir/comments.json"; then
    render_pr_comments "$run_dir/comments.json" > "$run_dir/comments.md"
    jq '[.[] | select(.resolved == false and .outdated == false)]' "$run_dir/comments.json" \
      > "$run_dir/comments.live.json"
    render_pr_comments "$run_dir/comments.live.json" > "$run_dir/comments.live.md"
  else
    rc=1
    local note
    note="COMMENTS NOT READ — this PR may have some. GitHub answered: $(tail -1 "$run_dir/comments.json.err")
\`dual-review next $run_dir\` asks again."
    info "WARNING: $note"
    [[ -f "$run_dir/comments.json" ]] || tee "$run_dir/comments.md" > "$run_dir/comments.live.md" <<<"$note"
  fi
  rm -f "${run_dir:?}/comments.json.err"
  return $rc
}

cmd_comments() {
  local run_dir="${1:?run_dir}"
  # shellcheck disable=SC1091
  source "$run_dir/config.env"
  read_pr_comments "$OWNER_REPO" "$PR_NUM" "$run_dir" || exit 1
  echo "$(jq length "$run_dir/comments.json") comments, $(jq length "$run_dir/comments.live.json") unresolved and current — $run_dir/comments.md"
}

# ── related PRs ──────────────────────────────────────────────────────────────
# Two things the base branch alone does not reveal: commits on this branch that
# belong to OTHER PRs (a parent that was squash-merged leaves its original
# commits here, so the diff silently includes its work), and open PRs touching
# the same files (a finding or a "follow-up" may already be handled there).
# A PR based on this PR's own branch is neither: merged, its commits are this PR's
# work; open, it is a child that repeats them. <head_ref> is empty for a fork,
# whose branch no PR here can be based on.
find_related_prs() {
  local owner_repo="$1" num="$2" src_repo="$3" merge_base="$4" head_oid="$5" changed="$6" out="$7" head_ref="$8"
  local sha prs="" others
  while read -r sha; do
    others=$(gh api "repos/$owner_repo/commits/$sha/pulls" 2>/dev/null \
      | jq -r --argjson n "$num" --arg head "$head_ref" '.[] | select(.number != $n and .base.ref != $head)
          | "#\(.number) (\(if .merged_at then "merged" else .state end)) \(.title)"') || continue
    [[ -n "$others" ]] && prs+="$others"$'\n'
  done < <(git -C "$src_repo" rev-list --max-count 60 "$merge_base..$head_oid" 2>/dev/null)
  local overlapping
  overlapping=$(gh pr list --repo "$owner_repo" --state open --limit 100 --json number,title,files 2>/dev/null \
    | jq -r --argjson n "$num" --rawfile ch "$changed" '
        ($ch | split("\n") | map(select(length > 0))) as $mine
        | .[] | select(.number != $n)
        | [.files[].path | select(IN($mine[]))] as $shared
        | select(($shared | length) > 0)
        | "#\(.number) \(.title) — shares: \($shared[:5] | join(", "))\(if ($shared|length) > 5 then " …" else "" end)"' 2>/dev/null) || overlapping=""
  {
    echo "# Related pull requests"
    echo
    echo "## Other PRs whose commits are in this PR's diff"
    if [[ -n "$prs" ]]; then
      echo "These commits belong to another PR. If that PR is merged, this branch carries"
      echo "its pre-squash commits and the diff includes work that is not this PR's."
      echo
      sort -u <<<"$prs" | sed '/^$/d; s/^/- /'
    else echo "None found."; fi
    echo
    echo "## Open PRs touching the same files"
    if [[ -n "$overlapping" ]]; then sed 's/^/- /' <<<"$overlapping"; else echo "None found."; fi
  } > "$out"
  # Only a MERGED other PR means hidden stacking; an open one is a visible parent
  # or a sibling, which the base-branch check and the listing already cover.
  grep -q '(merged)' <<<"$prs"
}

# The open PRs stacked on branch <ref>, nearest first, a line each. Their commits are
# fetched, so a reviewer can look whether one of them repairs a defect. It stops at the
# default branch, on which nearly every PR stands.
stacked_above() {
  local owner_repo="$1" queue="$2"$'\n' src_repo="$3" default_branch="$4" ref num oid head title seen=" "
  while [[ -n "$queue" ]]; do
    ref="${queue%%$'\n'*}" queue="${queue#*$'\n'}"
    [[ "$ref" != "$default_branch" ]] || continue
    while IFS=$'\t' read -r num oid head title; do
      [[ "$seen" != *" $num "* ]] && git -C "$src_repo" fetch -q origin "pull/$num/head" 2>/dev/null || continue
      echo "> - #$num at \`$oid\`: $title"
      seen+="$num " queue+="$head"$'\n'
    done < <(gh pr list --repo "$owner_repo" --base "$ref" --state open --json number,title,headRefName,headRefOid,isCrossRepository 2>/dev/null \
      | jq -r '.[] | select(.isCrossRepository | not) | [.number, .headRefOid, .headRefName, .title] | @tsv')
  done
}

# Checks out up to three pull requests of the owner's other repositories that the PR's text
# names into <dir>, each at its own commit, and prints a line for each. Another owner's is not
# fetched, because anybody can name one. A PR from a fork gets none: a stranger wrote its text,
# and the owner's other repositories may be private.
checkout_linked() {
  local owner_repo="$1" src_repo="$2" dir="$3" meta="$4" left=3 rest="" repo num to origin about
  origin=$(git -C "$src_repo" remote get-url origin)
  [[ $(jq .isCrossRepository <<<"$meta") == false ]] || left=0
  while read -r repo num; do
    if (( left == 0 )); then rest+=" $repo#$num"; continue; fi
    left=$((left - 1)) to="$dir/${repo##*/}-$num"
    if [[ "$origin" == *"$owner_repo"* ]] \
        && about=$(gh pr view "$num" --repo "$repo" --json state,title -q '"\(.state | ascii_downcase): \(.title)"' 2>/dev/null) \
        && git init -q "$to" \
        && GIT_TERMINAL_PROMPT=0 run_with_timeout 300 git -C "$to" fetch -q --depth 1 "${origin/"$owner_repo"/$repo}" "pull/$num/head" 2>/dev/null \
        && GIT_LFS_SKIP_SMUDGE=1 git -C "$to" -c core.hooksPath=/dev/null checkout -q --detach FETCH_HEAD 2>/dev/null; then
      echo "- \`$to\`: $repo#$num at $(git -C "$to" rev-parse HEAD), $about"
    else
      rm -rf "${to:?}"
      info "WARNING: the PR names $repo#$num, which could not be read"
    fi
  done < <(jq -r --arg self "$owner_repo" '($self | split("/")[0]) as $owner
      | [.body // "" | scan("(?<![\\w.-])" + $owner + "/([\\w.-]+)(?:#|/pull/)([0-9]+)") | "\($owner)/\(.[0]) \(.[1])"]
      | unique[] | select(startswith($self + " ") | not)' <<<"$meta")
  [[ -z "$rest" ]] || info "WARNING: not read, because at most three are and none for a PR from a fork:${rest:0:500}"
}

# The finished runs of a PR, oldest first, as `<start> <head> <base> <run dir>` lines; the
# start is the end of the folder's name.
finished_runs() {
  local url="$1" meta dir
  grep -lF "$url" "$RUNS_ROOT"/*/pr.json 2>/dev/null | while IFS= read -r meta; do
    dir="${meta%/pr.json}"
    [[ ! -s "$dir/final.md" ]] || jq -r --arg u "$url" --arg d "$dir" --arg start "${dir: -15}" \
      'select(.url == $u) | "\($start) \(.headRefOid) \(.baseRefName) \($d)"' "$meta"
  done | sort
}

# Ends `prepare` with an old run's ledger in place of a new review; $2 says what was reviewed.
already_reviewed() {
  info "ALREADY REVIEWED: $2, so no new one was started. Its result, from $1/final.md:"
  cat "$1/final.md" >&2
  info "To review it again: --force"
  exit 3
}

# True when <new head> is what git makes of <old head> on <new merge base> by itself: the PR was
# rebased, or took in its base, and nothing else. A git before 2.38 cannot tell, nor can one that lacks
# the old commit: then it is a new review.
only_rebased() {
  local src_repo="$1" old_head="$2" merge_base="$3" head="$4" tree
  tree=$(git -C "$src_repo" merge-tree --write-tree "$merge_base" "$old_head" 2>/dev/null) \
    && [[ "$tree" == "$(git -C "$src_repo" rev-parse "$head^{tree}")" ]]
}

# The failing checks of the PR's head, each with what its GitHub Actions log says about
# the failure and how that log ends: a reviewer has no network to look for itself.
# Prints the count.
write_checks() {
  local owner_repo="$1" num="$2" out="$3" all link name log
  all=$(gh pr checks "$num" --repo "$owner_repo" --json name,bucket,link 2>/dev/null || true)
  jq -r 'select(type == "array") | "\(map(select(.bucket == "fail")) | length) of \(length) checks fail, \(map(select(.bucket == "pending")) | length) still run"' \
    <<<"$all" 2>/dev/null | tee "$out" || true
  [[ -s "$out" ]] || { echo "the PR's checks could not be read, or it has none" | tee "$out"; return; }
  jq -r '.[] | select(.bucket == "fail") | "\(.link)\t\(.name)"' <<<"$all" | while IFS=$'\t' read -r link name; do
    printf '\n## %s\n%s\n' "$name" "$link"
    [[ "$link" =~ ^https://github\.com/.*/job/([0-9]+) ]] || continue
    # Each line is `job<tab>step<tab>time text`.
    log=$(gh run view --repo "$owner_repo" --job "${BASH_REMATCH[1]}" --log-failed </dev/null 2>/dev/null \
      | cut -f3- | cut -d' ' -f2- | cut -c1-400) || true
    printf '```\n%s\n[…]\n%s\n```\n' "$(grep -A2 -E 'FAIL|[Ff]ailed|[Ee]rror' <<<"$log" | head -60)" "$(tail -20 <<<"$log")"
  done >> "$out"
}

# Re-review: writes prior.md (the prior run's ledger) and delta.patch (prior head
# → current head, when it moved) into run_dir, and prints the brief's re-review note.
write_prior() {
  local since="$1" run_dir="$2" src_repo="$3" head_oid="$4"
  local prior_head; prior_head=$(jq -r .headRefOid "$since/pr.json")
  {
    echo "# Prior review of this PR"
    echo
    echo "Prior run: $since — reviewed head $prior_head. Current head: $head_oid."
    echo
    if [[ -f "$since/final.md" ]]; then cat "$since/final.md"
    elif [[ -f "$since/venn.md" ]]; then
      echo "(The prior run left no final.md ledger; its Venn diagram follows. Dispositions are unknown.)"
      echo; cat "$since/venn.md"
    else echo "(The prior run left neither final.md nor venn.md.)"; fi
  } > "$run_dir/prior.md"
  if [[ "$prior_head" == "$head_oid" ]]; then :
  elif git -C "$src_repo" cat-file -e "${prior_head}^{commit}" 2>/dev/null; then
    # Limited to the PR's own files: a merge from the base between the two heads
    # would otherwise flood the delta with unrelated base-branch changes.
    local pr_files=() f
    while IFS= read -r f; do [[ -n "$f" ]] && pr_files+=("$f"); done < "$run_dir/changed_files.txt"
    pr_diff "$src_repo" "$prior_head" "$head_oid" -- ${pr_files[@]+"${pr_files[@]}"} \
      > "$run_dir/delta.patch" || true
  else
    info "prior head $prior_head is not in the local repo (force-push or gc) — no delta.patch"
  fi
  # Plain if/elif, not `$( [[ … ]] && … )`: an assignment whose last command
  # substitution fails aborts the script under set -e, and an empty delta is normal.
  local delta_clause=""
  if [[ -s "$run_dir/delta.patch" ]]; then
    delta_clause=", and the change since is \`$run_dir/delta.patch\`"
  elif [[ "$prior_head" == "$head_oid" ]]; then
    delta_clause=" — the head has not moved since"
  fi
  printf '%s\n' "> **This is a re-review.** A prior run reviewed head \`$prior_head\`; its findings,
> their dispositions and what was posted are in \`$run_dir/prior.md\`$delta_clause.
> Still review the whole PR. Read prior.md first: report every prior finding that is
> still present (same root cause, even if unchanged), and do not re-raise one that
> prior.md records as rejected, rebutted by the author, deferred by the author (a
> ticket, a follow-up), or declined by the user unless the code it rests on changed
> since — then say what changed."
}

# The diff as GitHub prints it, whatever the user's git config says about diffs.
# Its a/ b/ prefixes and hunks are read by `anchors` and by other tools.
pr_diff() {
  git -C "$1" -c core.attributesFile=/dev/null -c core.quotePath=true -c diff.suppressBlankEmpty=false \
    -c diff.orderFile=/dev/null diff --no-ext-diff --no-textconv --no-color --submodule=short \
    --diff-algorithm=myers -M -U3 --inter-hunk-context=0 --src-prefix=a/ --dst-prefix=b/ "${@:2}"
}

# Prints <template> with its {{KEY}}s filled from a JSON object file, in one jq
# pass that never re-scans a value, so a diff's JSX `{{ }}`, `${VAR}` or `&` is
# copied verbatim. A key with no value fails instead of reaching a reviewer as
# literal text; an empty value counts as filled.
fill_template() {
  local template="$1" vals="$2" missing
  missing=$(jq -rn --rawfile t "$template" --slurpfile v "$vals" \
    '[$t | scan("\\{\\{([A-Z_]+)\\}\\}") | .[0]] | unique - ($v[0] | keys) | map("{{\(.)}}") | join(" ")')
  [[ -z "$missing" ]] || die "render: unfilled placeholders in $template: $missing"
  jq -jn --rawfile t "$template" --slurpfile v "$vals" \
    '$v[0] as $v | $t | gsub("\\{\\{(?<k>[A-Z_]+)\\}\\}"; $v[.k] | tostring)'
}

# ── prepare ──────────────────────────────────────────────────────────────────
# Builds the shared snapshot both reviewers see: PR metadata, the full diff, and
# a detached worktree at the PR head so file reads land on the right revision.
cmd_prepare() {
  local pr="" task="" claude_model="$CLAUDE_MODEL" claude_effort="$CLAUDE_EFFORT"
  local peer_model="" peer_effort="" timeout_s=2400
  local since="" force="" context_repos=()
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --pr)            pr="$2"; shift 2 ;;
      --task)          task="$2"; shift 2 ;;
      --claude-model)  claude_model="$2"; shift 2 ;;
      --claude-effort) claude_effort="$2"; shift 2 ;;
      --peer)          PEER="$2"; shift 2 ;;
      --peer-model)    peer_model="$2"; shift 2 ;;
      --peer-effort)   peer_effort="$2"; shift 2 ;;
      --timeout)       timeout_s="$2"; shift 2 ;;
      --since)         since="$2"; shift 2 ;;
      --force)         force=1; shift ;;
      --context-repo)  [[ -d "$2" ]] || die "--context-repo: no such directory: $2"
                       context_repos+=("$(cd "$2" && pwd)"); shift 2 ;;
      *) die "unknown flag: $1" ;;
    esac
  done
  [[ -n "$pr" ]] || die "--pr is required (URL or number)"
  [[ -n "$task" ]] || task="Do a thorough review. Surface any issues or bugs as blocking or non-blocking."
  # A model or an effort needs a peer to belong to.
  [[ -n "$PEER" || -z "$peer_model$peer_effort" ]] || die "--peer-model and --peer-effort need --peer"
  if [[ -n "$since" ]]; then
    [[ -d "$since" ]] || since="$RUNS_ROOT/$since"  # `dual-review runs` prints names
    [[ -f "$since/config.env" && -f "$since/pr.json" ]] || die "--since: $since is not a dual-review run dir"
  fi
  require_tools

  local src_repo; src_repo=$(git rev-parse --show-toplevel 2>/dev/null) \
    || die "not inside a git repository; cd to a checkout of the PR's repo first"

  local owner_repo
  if [[ "$pr" == http* ]]; then
    owner_repo=$(sed -E 's#https?://[^/]+/([^/]+/[^/]+)/pull/.*#\1#' <<<"$pr")
    pr=$(sed -E 's#.*/pull/([0-9]+).*#\1#' <<<"$pr")
  else
    owner_repo=$(gh repo view --json nameWithOwner -q .nameWithOwner) \
      || die "could not determine the repository; pass a full PR URL"
  fi

  info "fetching PR metadata…"
  local meta
  meta=$(gh pr view "$pr" --repo "$owner_repo" --json \
    number,title,url,author,baseRefName,baseRefOid,headRefName,headRefOid,body,additions,deletions,changedFiles,files,isCrossRepository)

  local num head_oid slug
  num=$(jq -r .number <<<"$meta")
  head_oid=$(jq -r .headRefOid <<<"$meta")
  # Named after the PR's repository: the checkout may be a worktree named after a branch.
  slug="${owner_repo##*/}-pr${num}-$(date +%Y%m%d-%H%M%S)"

  # A commit reviewed before has its answer already; an older one makes this a re-review.
  local runs same
  runs=$(finished_runs "$(jq -r .url <<<"$meta")" || true)
  same=$(awk -v h="$head_oid" -v b="$(jq -r .baseRefName <<<"$meta")" '$2 == h && $3 == b' <<<"$runs" | tail -1 | cut -d' ' -f4-)
  [[ -z "$same" || -n "$force" ]] || already_reviewed "$same" "this commit has a finished review"
  [[ -n "$since" ]] || since=$(tail -1 <<<"$runs" | cut -d' ' -f4-)

  PEER_WHY="named by the user"
  [[ -n "$PEER" ]] || choose_peer "$(jq '.additions + .deletions' <<<"$meta")" "$since" "$meta"
  require_peer
  case "$PEER" in
    agy)   : "${peer_model:=$AGY_MODEL}" ;;
    codex) : "${peer_model:=$CODEX_MODEL}" "${peer_effort:=$CODEX_EFFORT}" ;;
    *)     : "${peer_model:=$SONNET_MODEL}" "${peer_effort:=$SONNET_EFFORT}" ;;
  esac
  # One model twice agrees with itself. Beside Codex the second Claude model takes rounds too, so it is
  # compared on every run. An alias and the full name of a model hold each other.
  local second="$SONNET_MODEL"; [[ $PEER != sonnet ]] || second="$peer_model"
  [[ "$claude_model" != *"$second"* && "$second" != *"$claude_model"* ]] \
    || die "the two Claude reviewers are the same model ($claude_model, $second). Take another one for the first (--claude-model, or claude_model in the settings) or for the second (--peer sonnet --peer-model, or sonnet_model in the settings)"

  local run_dir="$RUNS_ROOT/$slug"
  # A checkout of its own: another run of this PR may still be reading in its one.
  local wt="$WORKTREE_ROOT/${owner_repo##*/}/pr-${num}-${slug: -15}-review" old
  mkdir -p "$run_dir"
  # A prepare that dies halfway leaves a run dir that looks like a run; config.env
  # is written last, so its absence marks the dir as a stub to remove.
  PREP_RUN_DIR="$run_dir"
  trap '[[ -n "${PREP_RUN_DIR:-}" && ! -f "$PREP_RUN_DIR/config.env" ]] && rm -rf "$PREP_RUN_DIR"; true' EXIT
  jq . <<<"$meta" > "$run_dir/pr.json"

  info "checking out PR head $head_oid into a worktree…"
  local fetch_err
  fetch_err=$(git -C "$src_repo" fetch -q origin "pull/${num}/head" 2>&1) || {
    local hint=""
    [[ "$fetch_err" == *refs/prefetch* ]] && hint=" — stale maintenance prefetch refs; delete them with: git -C $src_repo for-each-ref --format='%(refname)' refs/prefetch | xargs -n1 git -C $src_repo update-ref -d"
    die "could not fetch pull/${num}/head: ${fetch_err}${hint}"
  }

  # The diff must be against the PR's OWN base, not the default branch. On a
  # stacked PR those differ, and diffing against main would attribute the parent
  # branch's changes to this PR.
  local base_ref base_oid default_branch stacked=unknown merge_base="" base_local="refs/dual-review/base-${num}" base_err=""
  base_ref=$(jq -r .baseRefName <<<"$meta")
  base_oid=$(jq -r .baseRefOid <<<"$meta")
  default_branch=$(gh repo view "$owner_repo" --json defaultBranchRef -q .defaultBranchRef.name 2>/dev/null || echo "")
  [[ -z "$default_branch" ]] || stacked=$([[ "$base_ref" == "$default_branch" ]] && echo no || echo yes)
  # A head that is its own merge base was merged: that branch no longer shows where it left.
  merge_base_with() { git -C "$src_repo" merge-base "$1" "$head_oid" 2>/dev/null | grep -vx "$head_oid"; }
  if base_err=$(git -C "$src_repo" fetch -q origin "+refs/heads/${base_ref}:$base_local" 2>&1); then
    merge_base=$(merge_base_with "$base_local" || true)
  else base_local=""; fi
  # The base commit GitHub names still gives the merge base when the branch is gone,
  # merged into, or was refused once. It is a tip, never the merge base itself.
  if [[ -z "$merge_base" ]]; then
    git -C "$src_repo" cat-file -e "$base_oid^{commit}" 2>/dev/null \
      || base_err+=$'\n'$(git -C "$src_repo" fetch -q origin "$base_oid" 2>&1) || true
    merge_base=$(merge_base_with "$base_oid" || true)
  fi
  [[ -n "$merge_base" ]] || die "no merge base with the PR's base '$base_ref', so its scope is unknown: ${base_err:-the two share no commit here (a shallow clone?)}"

  local last_head last
  read -r _ last_head _ last <<<"$(awk -v b="$base_ref" '$3 == b' <<<"$runs" | tail -1)"
  if [[ -z "$force" && -n "$last" ]] && only_rebased "$src_repo" "$last_head" "$merge_base" "$head_oid"; then
    already_reviewed "$last" "the commit is new, but the change is the one that has a finished review (a rebase)"
  fi

  # From git, not from gh: GitHub cuts its file list at 100 and refuses a very large diff.
  info "writing the diff…"
  pr_diff "$src_repo" "$merge_base" "$head_oid" > "$run_dir/diff.patch"
  [[ -s "$run_dir/diff.patch" ]] || die "PR diff is empty — wrong PR, or no permission to read it"
  git -C "$src_repo" -c core.quotePath=false -c diff.orderFile=/dev/null diff --name-only -M "$merge_base" "$head_oid" > "$run_dir/changed_files.txt"

  # What unfinished runs of this repository left, once no round has started in it for a day; `next` makes it again.
  # The user may keep worktrees of their own beside them: those have another name or a branch, or git holds them as locked.
  while IFS= read -r old; do
    [[ "${old##*/}" =~ ^pr-[0-9]+(-[0-9]{8}-[0-9]{6})?-review$ ]] || continue
    ! git -C "$old" symbolic-ref -q HEAD >/dev/null 2>&1 || continue
    ! git -C "$src_repo" worktree remove --force "$old" 2>/dev/null || rm -rf "${old:?}-linked"
  done < <(find "${wt%/*}" -mindepth 1 -maxdepth 1 -type d -mmin +1440 2>/dev/null)
  # hooksPath is redirected because repos commonly run a dependency sync on
  # post-checkout; a read-only review worktree does not need one.
  git -C "$src_repo" -c core.hooksPath=/dev/null worktree add -q --detach "$wt" "$head_oid" \
    || die "could not create worktree at $head_oid"

  # Integrity check: GitHub's file list and count must agree with the local diff.
  # When they don't, the snapshot is lying about the PR's scope.
  jq -r '.files[].path' <<<"$meta" | sort > "$run_dir/.api_files"
  sort "$run_dir/changed_files.txt" > "$run_dir/.local_files"
  if [[ -n "$(comm -23 "$run_dir/.api_files" "$run_dir/.local_files")" \
        || "$(wc -l < "$run_dir/.local_files")" -ne "$(jq .changedFiles <<<"$meta")" ]]; then
    diff "$run_dir/.api_files" "$run_dir/.local_files" > "$run_dir/diff_scope_mismatch.txt" || true
    info "WARNING: GitHub's file list and merge-base..head disagree — see diff_scope_mismatch.txt"
  fi
  rm -f "${run_dir:?}/.local_files" "${run_dir:?}/.api_files"

  info "fetching existing PR comments…"
  local n_comments=unread n_live=unread
  if read_pr_comments "$owner_repo" "$num" "$run_dir"; then
    n_comments=$(jq length "$run_dir/comments.json") n_live=$(jq length "$run_dir/comments.live.json")
  fi

  info "reading the PR's checks and libraries…"
  local checks; checks=$(write_checks "$owner_repo" "$num" "$run_dir/checks.md")
  # Its source folders join the context repos, so the reviewers may read them.
  python3 "$SKILL_DIR/scripts/pr_facts.py" libraries "$src_repo" "$wt" "$run_dir/changed_files.txt" "$run_dir/libraries.md" \
    > "$run_dir/context_repos.txt" || echo "The libraries could not be listed." > "$run_dir/libraries.md"
  local questions; questions=$(python3 "$SKILL_DIR/scripts/pr_facts.py" questions "$run_dir/diff.patch") || questions=""
  questions+=$'\n\n'$(python3 -B "$SKILL_DIR/scripts/lessons.py" "$owner_repo")

  info "looking for related PRs…"
  local related_note=""
  if find_related_prs "$owner_repo" "$num" "$src_repo" "$merge_base" "$head_oid" \
       "$run_dir/changed_files.txt" "$run_dir/related_prs.md" \
       "$(jq -r 'select(.isCrossRepository | not) | .headRefName' <<<"$meta")"; then
    info "WARNING: commits from other PRs are in this diff — see related_prs.md (hidden stacking)"
    related_note="> **Commits from other pull requests are in this diff** — see
> \`$run_dir/related_prs.md\`. If such a PR is already merged, its work arrived here
> as pre-squash commits and is not this PR's change: do not report defects that
> belong to it, and say so when a finding sits only in that code."
  fi
  if grep -q '^- ' "$run_dir/related_prs.md" 2>/dev/null; then
    related_note+="${related_note:+$'\n\n'}\`$run_dir/related_prs.md\` lists related pull requests. Before suggesting
a follow-up, check whether one of them already does it."
  fi
  local above=""
  if [[ $(jq .isCrossRepository <<<"$meta") == false ]]; then
    above=$(stacked_above "$owner_repo" "$(jq -r .headRefName <<<"$meta")" "$src_repo" "$default_branch")
  fi
  if [[ -n "$above" ]]; then
    info "pull requests stacked on this one:"$'\n'"$above"
    related_note+="${related_note:+$'\n\n'}> **Open pull requests are stacked on this one**, nearest first:
$above
>
> Before you report a defect, look whether one of them repairs it: \`git show <commit>:<path>\`. If so, still report it, since this
> pull request brings it in, rate it \`non-blocking\`, and end its \`claim\` with: Fixed in #<number>, above."
  fi

  # Re-review: carry the prior run's outcome and the change since its head.
  local prior_note="" prior_head=""
  if [[ -n "$since" ]]; then
    prior_head=$(jq -r .headRefOid "$since/pr.json")
    prior_note=$(write_prior "$since" "$run_dir" "$src_repo" "$head_oid")
  fi

  local context_note="" linked
  linked=$(checkout_linked "$owner_repo" "$src_repo" "$wt-linked" "$meta")
  if [[ -n "$linked" ]]; then
    find "$wt-linked" -mindepth 1 -maxdepth 1 >> "$run_dir/context_repos.txt"
    info "pull requests of other repositories that this one names, checked out at their own commits:"$'\n'"$linked"
    context_note="This pull request names others in other repositories. Read them here, each at its own commit:
$linked
"
  fi
  if (( ${#context_repos[@]} )); then
    printf '%s\n' "${context_repos[@]}" >> "$run_dir/context_repos.txt"
    context_note+="Read-only checkouts of related repositories you may read: $(printf '`%s` ' "${context_repos[@]}")
They are NOT at a revision matched to this PR; say which revision you read when you cite one."
  elif [[ -z "$linked" ]]; then
    context_note="No other repository is available to you. A claim about code outside this
repository is tagged \`INFERRED:\` in \`evidence\`, which keeps its finding non-blocking."
  fi

  # The run may outlive a worktree it was started in, so it goes on from the main checkout.
  local main_repo; main_repo=$(git -C "$src_repo" worktree list --porcelain | sed -n '1s/^worktree //p')
  # The other commands source this file, and a branch name may hold `$(…)`.
  local kv
  for kv in \
    "RUN_DIR=$run_dir" \
    "SRC_REPO=$main_repo" \
    "WORKTREE=$wt" \
    "OWNER_REPO=$owner_repo" \
    "PR_NUM=$num" \
    "PR_URL=$(jq -r .url <<<"$meta")" \
    "BASE_REF=$base_ref" \
    "BASE_LOCAL_REF=$base_local" \
    "MERGE_BASE=$merge_base" \
    "DEFAULT_BRANCH=$default_branch" \
    "STACKED=$stacked" \
    "COMMENTS_TOTAL=$n_comments" \
    "COMMENTS_LIVE=$n_live" \
    "CLAUDE_MODEL=$claude_model" \
    "CLAUDE_EFFORT=$claude_effort" \
    "PEER=$PEER" \
    "PEER_MODEL=$peer_model" \
    "PEER_EFFORT=$peer_effort" \
    "PEER_WHY=$PEER_WHY" \
    "AGENT_TIMEOUT=$timeout_s" \
    "SKILL_VERSION=$MODULE_VERSION" \
    "PRIOR_RUN=$since" \
    "PRIOR_HEAD=$prior_head"
  do printf '%s=%q\n' "${kv%%=*}" "${kv#*=}"; done > "$run_dir/config.env"
  printf '%s' "$task" > "$run_dir/task.txt"

  local stacked_note="This PR targets \`$base_ref\`, and the diff is computed against merge base \`$merge_base\`."
  if [[ $stacked == yes ]]; then
    stacked_note="> **This PR is stacked.** Its base is \`$base_ref\`, not the default
> branch \`$default_branch\`. Your diff is this PR's own changes only, computed
> against merge base \`$merge_base\`. Anything that arrived via the parent branch
> is not this PR's work: do not review it, and do not report a defect the parent
> introduced. If a defect here is only reachable because of how the parent branch
> behaves, say so explicitly in your evidence."
  fi

  # Round-1 briefs: byte-identical except the id prefix each reviewer must use.
  mkdir -p "$run_dir/round1"
  local who prefix
  for who in claude "$PEER"; do
    case "$who" in claude) prefix=CC- ;; agy) prefix=AG- ;; sonnet) prefix=SN- ;; *) prefix=CX- ;; esac
    jq --arg rd "$run_dir" --arg mb "$merge_base" --arg id "$prefix" --arg task "$task" \
      --arg stacked "$stacked_note" --arg related "$related_note" --arg prior "$prior_note" --arg context "$context_note" --arg questions "$questions" '
      {PR_URL: .url, PR_TITLE: .title, PR_AUTHOR: .author.login,
       PR_BASE: .baseRefName, PR_BASE_OID: .baseRefOid, PR_HEAD: .headRefName, PR_HEAD_OID: .headRefOid,
       PR_CHANGED: .changedFiles, PR_ADDITIONS: .additions, PR_DELETIONS: .deletions,
       MERGE_BASE: $mb, RUN_DIR: $rd, ID_PREFIX: $id, TASK: $task,
       STACKED_NOTE: $stacked, RELATED_NOTE: $related, PRIOR_NOTE: $prior, CONTEXT_NOTE: $context, QUESTIONS_NOTE: $questions}' \
      <<<"$meta" > "$run_dir/round1/values.json"  # `replay` fills another brief from it
    fill_template "$SKILL_DIR/references/review-brief.md" "$run_dir/round1/values.json" > "$run_dir/round1/$who.prompt.md"
  done

  info "base=$base_ref  merge-base=$merge_base  stacked=$stacked"
  info "existing comments: $n_comments total, $n_live unresolved and current (status bots left out)"
  info "$checks"
  [[ -z "$since" ]] || info "re-review of $since (prior head $prior_head) — see prior.md"
  info "skill version: $MODULE_VERSION"
  info "first reviewer: $claude_model/$claude_effort"
  info "second reviewer: $peer_model${peer_effort:+/$peer_effort} — $PEER_WHY"
  info "its sandbox: $(sandbox_note)"
  echo "$run_dir"
}

# Starts one reviewer in the background in the PR worktree; the caller collects
# $!. `|| rc=$?` is load-bearing: the subshell inherits `set -e`, so a bare
# failing launch would end it before the exit code is written, and every
# non-zero exit (credits, auth, timeout's 124) would surface as "exit ?".
launch_side() {
  local dir="$1" who="$2" out="$3"; shift 3
  (
    cd "$WORKTREE" || exit 1
    rc=0
    run_with_timeout "$AGENT_TIMEOUT" "$@" </dev/null >"$out" 2>"$dir/$who.log" || rc=$?
    echo "$rc" > "$dir/$who.exit"
  ) &
}

# Moves a side's earlier results to <round>/attempt-N/, so a failed try stays on record.
archive_attempt() {
  local dir="$1" who="$2" f n=1 prev=0
  for f in "$dir/$who".*; do [[ -e "$f" && "$f" != *.prompt.md ]] && prev=1; done
  [[ $prev == 1 ]] || return 0
  while [[ -e "$dir/attempt-$n/$who.exit" || -e "$dir/attempt-$n/$who.status" || -e "$dir/attempt-$n/$who.log" ]]; do n=$((n + 1)); done
  mkdir -p "$dir/attempt-$n"
  for f in "$dir/$who".*; do [[ "$f" == *.prompt.md ]] || mv "$f" "$dir/attempt-$n/"; done
  info "$who: earlier attempt moved to $dir/attempt-$n/"
}

# ── run ──────────────────────────────────────────────────────────────────────
# Dispatches the reviewers in parallel and blocks until both settle. Call this
# with run_in_background and poll `status`; a real review takes minutes.
#
# A side with no prompt file is skipped (an empty docket), and --only re-runs one
# side while leaving the other's results alone. Any earlier attempt of a side
# being launched is moved to <round>/attempt-N/ first, so a failed try stays on
# record and nobody has to rename files or hand-write a .status to recover.
cmd_run() {
  local only=""
  local args=()
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --only) only="$2"; shift 2 ;;
      *) args+=("$1"); shift ;;
    esac
  done
  local run_dir="${args[0]:?run_dir}" round="${args[1]:?round name}" schema="${args[2]:?schema name}"
  # shellcheck disable=SC1091
  source "$run_dir/config.env"
  check_peer
  [[ -z "$only" || "$only" == claude || "$only" == "$PEER" ]] || die "--only takes claude or $PEER"
  local dir="$run_dir/$round"
  local schema_file="$SKILL_DIR/schemas/${schema}.json"
  [[ -f "$schema_file" ]] || die "no such schema: $schema_file"

  local sides=() who
  for who in claude "$PEER"; do
    [[ -z "$only" || "$only" == "$who" ]] || continue
    if [[ -f "$dir/$who.prompt.md" ]]; then sides+=("$who")
    elif [[ -n "$only" ]]; then die "--only $who: no $dir/$who.prompt.md"
    fi
  done
  (( ${#sides[@]} )) || die "no prompts in $dir (write claude.prompt.md and/or $PEER.prompt.md first)"
  # A second run would write the same files and take over the first one's status.
  for who in claude "$PEER"; do
    ! round_alive "$dir" "$who" || die "a run of $round is still going (its $who side); wait for it to end, then run again"
  done
  # Lets `status` tell a round that is alive from one that was killed. A side can
  # outlive a killed run and still record its result, so it gets its own file below.
  echo $$ > "$dir/run.pid"

  # A prompt not built with `render` can carry an unfilled placeholder, which is
  # silent: the agent receives the literal {{DOCKET}} and answers around it.
  # Cheaper to refuse the launch than to debug the verdicts. Only a line taken
  # unchanged from a brief template counts: a finding may quote a {{NAME}}.
  local unfilled
  unfilled=$(for who in "${sides[@]}"; do
    grep -hFxf <(grep -hE '\{\{[A-Z_]+\}\}' "$SKILL_DIR"/references/*.md) "$dir/$who.prompt.md" || true
  done | sort -u)
  [[ -z "$unfilled" ]] || die "unfilled placeholders in $dir prompts: $unfilled"

  # Codex reads the PR once and later only defends its own blocking findings, which is
  # what round3 holds. Sonnet takes its other rounds, and round3 too when round 1 had to
  # fall back to Sonnet: those findings are not Codex's.
  local standin=""
  if [[ $PEER == codex && $schema != findings ]]; then
    if [[ $round != round3 ]]; then standin="codex runs only round1 and round3"
    elif grep -q fallback "$run_dir/round1/codex.status" 2>/dev/null; then standin="round1 fell back to it"; fi
  fi

  # Both reviewers read untrusted PR content (diff, description, comments) from a
  # worktree whose .claude/ and .codex/ the PR author controls, so claude and
  # codex each run on an allow-list with no network, no inherited user config,
  # and no MCP or skills. agy has no such flags.
  local peer_bin="" codex_iso=()
  [[ $PEER == sonnet || -n "$standin" ]] || peer_bin=$(resolve_"$PEER")
  if [[ $PEER == codex && -z "$standin" ]]; then
    # --ignore-user-config drops user MCP servers and project trust entries (so the
    # PR's own .codex/ layers stay untrusted); --ignore-rules drops execpolicy rules
    # that could run commands outside the sandbox; apps traffic bypasses the sandbox.
    # The user's skills list costs about 6k tokens a call and no reviewer needs it.
    local codex_sandbox; codex_sandbox=$(codex_sandbox_mode)
    codex_iso=(--sandbox "$codex_sandbox" --add-dir "$RUN_DIR"
      --ignore-user-config --ignore-rules
      -c approval_policy='"never"' -c features.apps=false -c skills.include_instructions=false
      -c web_search='"disabled"' -c shell_environment_policy.inherit='"core"')
  fi
  # --setting-sources "" keeps the PR's .claude/settings.json and the user's allow
  # rules out; --tools removes Skill/WebFetch/Agent outright; dontAsk denies any
  # Bash outside the read-only built-ins and this allow-list (curl, gh, rm…).
  local ro_git=(diff show log blame) claude_allow="Read,Grep,Glob" claude_git="" v
  for v in "${ro_git[@]}"; do claude_allow+=",Bash(git $v:*)"; claude_git+="${claude_git:+, }\`git $v\`"; done
  # Prepended to every Claude round, so its first call is not a denied `ls` or `cat`.
  local claude_tools_note="**Tools in this run:** Read, Grep and Glob, and Bash only for $claude_git. \
Every other shell command (ls, cat, grep, find, rg, sed) is denied — read and search with Read, Grep and Glob."
  local claude_iso=(--permission-mode dontAsk --setting-sources "" --strict-mcp-config
    --tools "Read,Grep,Glob,Bash"
    --allowedTools "$claude_allow"
    --add-dir "$RUN_DIR")
  local context_dirs=()
  if [[ -f "$run_dir/context_repos.txt" ]]; then
    local d; while IFS= read -r d; do [[ ! -d "$d" ]] || context_dirs+=(--add-dir "$d"); done < "$run_dir/context_repos.txt"
  fi
  # A Claude reviewer on <who>'s prompt, answering into <who>.raw.json; an optional
  # fourth argument is a path pattern its Read is denied.
  launch_claude() {
    local who="$1" model="$2" effort="$3" settings='{"permissions":{"blockReadsOutsideWorkingDirectories":true}}'
    [[ -z "${4:-}" ]] || settings=$(jq -c --arg r "Read(/$4)" '.permissions.deny = [$r]' <<<"$settings")
    launch_side "$dir" "$who" "$dir/$who.raw.json" \
      claude -p "$claude_tools_note"$'\n\n'"$(cat "$dir/$who.prompt.md")" \
      --model "$model" --effort "$effort" \
      --output-format json --json-schema "$(cat "$schema_file")" \
      --settings "$settings" "${claude_iso[@]}" ${context_dirs[@]+"${context_dirs[@]}"}
  }
  # Records what a finished Claude reviewer on <who>'s files did; <ok> is the
  # status line of a good answer. claude wraps the answer in a result envelope whose
  # num_turns is its tool calls plus one, and the answer itself is one call, so two
  # turns or fewer, not counting denied calls, means it opened nothing.
  settle_claude() {
    local who="$1" name="$2" ok="$3" cause="gave no valid answer; see $1.log" said
    # Its own error, such as a limit that is reached, stands in the envelope and not in the log.
    said=$(jq -r 'select(.is_error) | .result // .subtype' "$dir/$who.raw.json" 2>/dev/null | head -1) || true
    [[ -z "$said" ]] || cause="gave no valid answer: ${said:0:300}"
    [[ "$(cat "$dir/$who.exit" 2>/dev/null)" != 124 ]] || cause=$(out_of_time)
    if jq -e '.structured_output // (.result | fromjson) | objects' "$dir/$who.raw.json" > "$dir/$who.json" 2>/dev/null \
        && [[ -s "$dir/$who.json" ]]; then  # jq 1.6 exits 0 on an empty file
      if jq -e '.num_turns - (.permission_denials // [] | length) > 2' "$dir/$who.raw.json" >/dev/null 2>&1; then echo "$ok" > "$dir/$who.status"; return; fi
      cause="read no code: it answered without opening a file, so its answer is unfounded"
    fi
    rm -f "${dir:?}/${who:?}.json"
    echo "failed (exit $(cat "$dir/$who.exit" 2>/dev/null || echo '?')): $name $cause" > "$dir/$who.status"
  }

  touch -c "$WORKTREE"  # in use, for the clean-up in `prepare`
  # Every check that can refuse the launch is above this line; only now move an
  # earlier attempt of the sides about to run out of the way.
  for who in "${sides[@]}"; do archive_attempt "$dir" "$who"; done
  # A side with no prompt that has never run is an empty docket, not a failure.
  for who in claude "$PEER"; do
    [[ -f "$dir/$who.prompt.md" || -f "$dir/$who.status" ]] || echo "skipped (no prompt — empty docket)" > "$dir/$who.status"
  done
  # The side --only leaves out keeps an ok result; anything else (never run, or a
  # failed attempt) would read as "running" or fail this run, so it says skipped.
  # A failed side left no usable <side>.json, so nothing stale needs moving.
  if [[ -n "$only" ]]; then
    who=$([[ $only == claude ]] && echo "$PEER" || echo claude)
    [[ "$(cat "$dir/$who.status" 2>/dev/null)" == ok* ]] || echo "skipped (--only $only)" > "$dir/$who.status"
  fi

  run_claude() {
    launch_claude claude "$CLAUDE_MODEL" "$CLAUDE_EFFORT"
    wait $! || true
    settle_claude claude claude ok
  }

  # A second Claude in the peer's place: the Claude side's flags, but the peer's prompt and
  # file names, so later rounds read it as the peer. The Claude side's answer may already
  # be there, so it is denied those files. <why> says why it is not the peer itself.
  run_claude_as_peer() {
    local model="$1" effort="$2" why="${3:-}"
    launch_claude "$PEER" "$model" "$effort" "$dir/claude.*"
    wait $! || true
    settle_claude "$PEER" "peer $model/$effort${why:+ ($why)}" "ok${why:+ — peer: $model/$effort ($why)}"
  }

  run_peer() {
    local who="$PEER"
    if [[ $who == sonnet ]]; then run_claude_as_peer "$PEER_MODEL" "$PEER_EFFORT"; return; fi
    if [[ -n "$standin" ]]; then run_claude_as_peer "$SONNET_MODEL" "$SONNET_EFFORT" "$standin"; return; fi
    if [[ $who == codex ]]; then
      launch_side "$dir" codex "$dir/codex.stdout" \
        "$peer_bin" exec "$(cat "$dir/codex.prompt.md")" \
        --model "$PEER_MODEL" -c model_reasoning_effort="$PEER_EFFORT" \
        "${codex_iso[@]}" \
        --output-schema "$schema_file" \
        --output-last-message "$dir/codex.raw.json"
    else
      # No --sandbox: on Linux it did not confine writes outside the workspace
      # (seen 2026-12-12, agy 1.5.29), and headless print mode cannot answer prompts.
      launch_side "$dir" agy "$dir/agy.stream.jsonl" \
        "$peer_bin" -p "$(cat "$dir/agy.prompt.md")" \
        --model "$PEER_MODEL" ${PEER_EFFORT:+--effort "$PEER_EFFORT"} \
        --dangerously-skip-permissions --disable-slash-commands \
        --add-dir "$RUN_DIR" ${context_dirs[@]+"${context_dirs[@]}"} \
        --output-format stream-json --json-schema "$schema_file"
    fi
    wait $! || true

    # codex writes the bare message; agy's last stream event carries it, only when
    # the turn succeeded.
    if [[ $who == codex ]]; then jq -e . "$dir/codex.raw.json" > "$dir/codex.json" 2>/dev/null || true
    else jq -se 'map(select(.event == "result")) | last | .result
        | select(.status == "SUCCESS") | .structured_output' "$dir/agy.stream.jsonl" > "$dir/agy.json" 2>/dev/null || true; fi

    # A reviewer that never ran a command in the worktree never read the code, and
    # the peer answers anyway when its sandbox cannot start or its account is dead.
    # Gate on evidence of reads rather than on one known error string.
    # The cause is looked for only once the round has failed: codex.log carries
    # command output, so a PR whose code mentions "401" or "bubblewrap" would
    # otherwise void a good review.
    local execs cause
    execs=$(peer_worktree_execs "$dir" "$RUN_DIR")
    if [[ -s "$dir/$who.json" && $execs -gt 0 ]] && jq -e 'type=="object"' "$dir/$who.json" >/dev/null 2>&1; then
      local items floor
      items=$(jq '(.findings // .verdicts // .assessments // []) | length' "$dir/$who.json")
      floor=$(( (items + 2) / 3 ))
      if [[ $schema != findings && $execs -lt $floor ]]; then
        echo "ok (low evidence: $execs worktree command(s) for $items item(s) — spot-check its citations)" > "$dir/$who.status"
      else echo "ok" > "$dir/$who.status"; fi
      return
    fi
    rm -f "${dir:?}/${who:?}.json"
    cause=$("${PEER}_failure_cause" "$dir")
    [[ -n "$cause" ]] || if [[ $execs -eq 0 && -f "$dir/$who.log" ]]; then
      cause="$who ran no successful read in the PR worktree — it read no code, so its findings are unfounded"
    else cause="no valid JSON answer; see $who.log"; fi
    echo "failed (exit $(cat "$dir/$who.exit" 2>/dev/null || echo '?')): $cause" > "$dir/$who.status"
    peer_out_of_credits "$cause" || return 0
    archive_attempt "$dir" "$who"
    info "$who: out of credits — re-running the peer as $SONNET_MODEL/$SONNET_EFFORT"
    run_claude_as_peer "$SONNET_MODEL" "$SONNET_EFFORT" "fallback: $who out of credits"
  }

  # Each side settles on its own, so a peer out of credits starts its fallback at
  # once instead of after the Claude side.
  local pids=() pid
  for who in "${sides[@]}"; do
    if [[ $who == claude ]]; then run_claude & else run_peer & fi
    pids+=($!); echo $! > "$dir/run.$who.pid"
  done
  for pid in "${pids[@]}"; do wait "$pid" || true; done
  rm -f "${dir:?}/run.pid" "${dir:?}/run.claude.pid" "${dir:?}/run.$PEER.pid"

  # Only the sides started this run decide its exit code.
  local rc=0
  for who in "${sides[@]}"; do
    case "$(cat "$dir/$who.status" 2>/dev/null)" in ok*|skipped*) ;; *) rc=1 ;; esac
  done
  cmd_status "$run_dir" "$round"
  return $rc
}

# ── render ───────────────────────────────────────────────────────────────────
# Fills a later-round brief template from the run's own facts, KEY=VALUE arguments
# and --from files.
cmd_render() {
  local template="${1:?template}" run_dir="${2:?run_dir}"; shift 2
  [[ -f "$template" ]] || die "render: no such template: $template"
  # shellcheck disable=SC1091
  source "$run_dir/config.env"
  # Values go through a file, not argv: Linux caps one argument at 128 KiB.
  # Global, not local: the EXIT trap fires after this function has returned.
  RENDER_VALS=$(mktemp "${TMPDIR:-/tmp}/dual-review-render.XXXXXX")
  trap 'rm -f "$RENDER_VALS" "$RENDER_VALS.new"' EXIT
  local vals="$RENDER_VALS"
  jq --arg rd "$run_dir" --arg mb "$MERGE_BASE" \
    '{PR_URL: .url, PR_HEAD: .headRefName, PR_HEAD_OID: .headRefOid, MERGE_BASE: $mb, RUN_DIR: $rd}' \
    "$run_dir/pr.json" > "$vals"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --from) jq -e 'type == "object"' "${2:?--from <file>}" >/dev/null 2>&1 || die "render: --from $2 is not a JSON object"
              jq -s '.[0] + .[1]' "$vals" "$2" > "$vals.new" && mv "$vals.new" "$vals"; shift 2 ;;
      *=*)    jq --arg k "${1%%=*}" --arg v "${1#*=}" '. + {($k): $v}' "$vals" > "$vals.new" && mv "$vals.new" "$vals"; shift ;;
      *) die "render: expected KEY=VALUE or --from <file>, got: $1" ;;
    esac
  done
  fill_template "$template" "$vals"
}

# True while the run of this round, or the given side of it, is alive.
round_alive() {
  local f
  for f in "$1/run.pid" "$1/run.$2.pid"; do
    [[ -s "$f" ]] && kill -0 "$(cat "$f")" 2>/dev/null && return 0
  done
  return 1
}

cmd_status() {
  local run_dir="${1:?run_dir}" round="${2:?round}"
  local dir="$run_dir/$round"
  # shellcheck disable=SC1091
  source "$run_dir/config.env"
  echo "second reviewer: ${PEER_MODEL:-$PEER}${PEER_EFFORT:+/$PEER_EFFORT}${PEER_WHY:+ — $PEER_WHY}"
  for who in claude "$PEER"; do
    if [[ -f "$dir/$who.status" ]]; then
      local n; n=$(jq -r '(.findings // .verdicts // .assessments // []) | length' "$dir/$who.json" 2>/dev/null || echo 0)
      echo "$who: $(cat "$dir/$who.status") — $n item(s) — $dir/$who.json"
    elif round_alive "$dir" "$who"; then echo "$who: running"
    else echo "$who: NOT RUNNING — no result, and no run of this round is alive; start it with \`run\`, or \`run --only $who\` when the other side has its result"
    fi
  done
}

# Lines an inline review comment can anchor to: the head-side ranges of every
# hunk in diff.patch. GitHub rejects a whole review (422) when one of its
# comments points outside them, so `dual-review finish` checks each anchor before posting.
# With <path> <line>, exits 0 when that line is anchorable and 1 when it is not.
cmd_anchors() {
  local run_dir="${1:?run_dir}" want_path="${2:-}" want_line="${3:-}"
  local ranges
  ranges=$(awk '
    # An added line that starts with `++ ` looks like a file header, so only the
    # lines before the first hunk are one. git ends a path with a space in a tab.
    /^diff --git / { header = 1; next }
    header && /^\+\+\+ / { path = substr($0, 5); sub(/\t$/, "", path); path = (path == "/dev/null") ? "" : (path ~ /^"/) ? "\"" substr(path, 4) : substr(path, 3); next }
    /^@@ / {
      header = 0
      split($3, h, ","); start = substr(h[1], 2) + 0; len = (h[2] == "") ? 1 : h[2] + 0
      if (path != "" && len > 0) print path "\t" start "\t" start + len - 1
    }' "$run_dir/diff.patch")
  if [[ -z "$want_path" ]]; then
    awk -F'\t' '{ print $1 ":" $2 "-" $3 }' <<<"$ranges"; return 0
  fi
  [[ "$want_line" =~ ^[0-9]+$ ]] || die "anchors: <line> must be a number"
  awk -F'\t' -v p="$want_path" -v l="$want_line" \
    '$1 == p && l >= $2 && l <= $3 { found = 1 } END { exit found ? 0 : 1 }' <<<"$ranges"
}

cmd_cleanup() {
  local run_dir="${1:?run_dir}"
  # shellcheck disable=SC1091
  source "$run_dir/config.env"
  git -C "$SRC_REPO" worktree remove --force "$WORKTREE" 2>/dev/null \
    && echo "removed worktree $WORKTREE" || echo "worktree already gone"
  rm -rf "${WORKTREE:?}-linked"
  if [[ -n "${BASE_LOCAL_REF:-}" ]]; then
    git -C "$SRC_REPO" update-ref -d "$BASE_LOCAL_REF" 2>/dev/null || true
  fi
  echo "run artifacts kept at $run_dir"
}

usage() {
  cat <<USAGE
usage: dual_review.sh <command>
  preflight [--peer codex|agy|sonnet]
  prepare --pr <url|number> --task <text>
          [--claude-model $CLAUDE_MODEL] [--claude-effort $CLAUDE_EFFORT]
          [--peer codex|agy|sonnet]   (default: the \`peer\` setting, else codex for the first
            review of 300+ changed lines while its limit has room, else sonnet)
          [--peer-model <model>] [--peer-effort <effort>] [--timeout 2400]
            codex: $CODEX_MODEL / $CODEX_EFFORT · sonnet: $SONNET_MODEL / $SONNET_EFFORT · agy: $AGY_MODEL / none
          [--since <prior run_dir>]   (default: this PR's newest finished run)
          [--context-repo <path>]...
          [--force]   review a commit that has a finished review, or is a mere rebase of one (without it: exit 3)
  run     [--only claude|<peer>] <run_dir> <round> <findings|verdicts|comment-verdicts>
  status  <run_dir> <round>
  render  <template> <run_dir> [KEY=VALUE]... [--from <values.json>]
  comments <run_dir>   reads the PR's comments again
  anchors <run_dir> [<path> <line>]
  cleanup <run_dir>
USAGE
}

if [[ "${1:-}" == -h || "${1:-}" == --help || "${2:-}" == -h || "${2:-}" == --help ]]; then usage; exit 0; fi
case "${1:-}" in
  preflight) shift; cmd_preflight "$@" ;;
  prepare)   shift; cmd_prepare "$@" ;;
  run)       shift; cmd_run "$@" ;;
  status)    shift; cmd_status "$@" ;;
  render)    shift; cmd_render "$@" ;;
  comments)  shift; cmd_comments "$@" ;;
  anchors)   shift; cmd_anchors "$@" ;;
  cleanup)   shift; cmd_cleanup "$@" ;;
  *) usage >&2; exit 2 ;;
esac
