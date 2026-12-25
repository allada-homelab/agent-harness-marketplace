#!/usr/bin/env bash
# `dual_review.sh run` must report what actually happened to each reviewer.
#
# Every case here is a failure seen in real runs: a non-zero codex exit that
# surfaced as "exit ?" (the launch subshell inherited set -e), an exhausted or
# logged-out account reported as "read no files", a codex that only ever read
# the run dir passing the evidence gate, and a one-side re-run that wiped the
# other side's result. `claude` and `codex` are stubs on PATH; CODEX_MODE picks
# the codex behaviour. An out-of-credits peer is re-run in the same round as
# Claude Sonnet, which CLAUDE_ARGS_OUT and CLAUDE_FAIL_ON observe. Sonnet is also the
# planned peer of most runs, and stands in for codex outside round1 and round3.
set -uo pipefail
# The host's chosen peer (a user may set it to agy) would change what a bare preflight does.
unset DUAL_REVIEW_PEER

cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
SCRIPT="$PWD/skills/dual-agent-pr-review/scripts/dual_review.sh"
SANDBOX="$(mktemp -d)"
export HOME="$SANDBOX/home"  # nor may the user's settings file
trap 'rm -rf "$SANDBOX"' EXIT

PASS=0; FAIL=0
pass() { PASS=$((PASS + 1)); printf "  PASS: %s\n" "$1"; }
fail() { FAIL=$((FAIL + 1)); printf "  FAIL: %s\n" "$1"; [[ -z "${2:-}" ]] || printf "       %s\n" "$2"; }
check() { local name="$1" want="$2" got="$3"; [[ "$got" == *"$want"* ]] && pass "$name" || fail "$name" "want *$want*, got: $got"; }

echo "── dual_review.sh run: status and exit reporting ──"

BIN="$SANDBOX/bin"; mkdir -p "$BIN"
cat > "$BIN/claude" <<'STUB'
#!/usr/bin/env bash
[[ -z "${CLAUDE_PROMPT_OUT:-}" ]] || printf '%s' "$2" > "$CLAUDE_PROMPT_OUT"
if [[ -n "${CLAUDE_ARGS_OUT:-}" ]]; then  # both sides write here at the same time
  until mkdir "$CLAUDE_ARGS_OUT.lock" 2>/dev/null; do sleep 0.1; done
  printf '%s\n' "$@" >> "$CLAUDE_ARGS_OUT"; rmdir "$CLAUDE_ARGS_OUT.lock"
fi
if [[ "${CLAUDE_MODE:-ok}" == limit ]]; then
  echo '{"type":"result","subtype":"success","is_error":true,"num_turns":1,"result":"You have hit your weekly limit · resets Dec 29, 4am"}'; exit 1
fi
[[ "${CLAUDE_MODE:-ok}" == ok ]] || exit 7
[[ -z "${CLAUDE_FAIL_ON:-}" || " $* " != *" $CLAUDE_FAIL_ON "* ]] || exit 8
if [[ -n "${FALLBACK_SEEN:-}" ]]; then
  if [[ " $* " == *" sonnet "* ]]; then : > "$FALLBACK_SEEN"
  else for _ in $(seq 100); do [[ -e "$FALLBACK_SEEN" ]] && break; sleep 0.1; done; [[ -e "$FALLBACK_SEEN" ]] || exit 9; fi
fi
[[ -z "${CLAUDE_HANG:-}" ]] || { echo $$ > "$CLAUDE_HANG"; exec sleep 60; }
printf '{"num_turns":%s,"permission_denials":%s,"structured_output":{"summary":"s","findings":[]}}\n' "${CLAUDE_TURNS:-3}" "${CLAUDE_DENIED:-[]}"
STUB
cat > "$BIN/codex" <<'STUB'
#!/usr/bin/env bash
[[ "$1" != login || "${CODEX_MODE:-ok}" != auth ]] || exit 1
[[ "$1" == sandbox || "$1" == login || "$1" == --version ]] && exit 0
if [[ "$1" == app-server ]]; then
  read -r _; read -r _; read -r _
  printf '{"id":2,"result":{"rateLimits":{"primary":{"usedPercent":%s,"windowDurationMins":300},"secondary":null}}}\n' "${CODEX_USED:-0}"; exit 0
fi
[[ -z "${CODEX_ARGS_OUT:-}" ]] || printf '%s\n' "$@" > "$CODEX_ARGS_OUT"
out=""; while [[ $# -gt 0 ]]; do [[ "$1" == --output-last-message ]] && out="$2"; shift; done
answer='{"summary":"s","findings":[]}'
[[ "${CODEX_ITEMS:-0}" -gt 0 ]] && answer=$(printf '{"verdicts":[%s],"withdrawn":[],"notes":""}' \
  "$(for i in $(seq "$CODEX_ITEMS"); do printf '%s{"finding_id":"CC-%d"}' "$([[ $i -gt 1 ]] && echo ,)" "$i"; done)")
case "${CODEX_MODE:-ok}" in
  ok)      printf 'exec\n/bin/bash -lc "sed -n 1,9p src/app.py" in /wt\n succeeded in 3ms:\n' >&2
           echo "$answer" > "$out" ;;
  rundir)  printf 'exec\n/bin/bash -lc "cat %s/diff.patch" in /wt\n succeeded in 3ms:\n' "$RUN_DIR_UNDER_TEST" >&2
           echo "$answer" > "$out" ;;
  mention) printf 'exec\n/bin/bash -lc "grep -n bubblewrap src/app.py" in /wt\n succeeded in 3ms:\n12: # 401 Unauthorized, out of credits, requires bubblewrap\n' >&2
           echo "$answer" > "$out" ;;
  credits) echo "ERROR: Your workspace is out of credits. Ask your workspace owner to refill in order to continue." >&2; exit 3 ;;
  model)   echo "ERROR: The 'gpt-9' model is not supported when using Codex with a ChatGPT account." >&2; exit 1 ;;
  auth)    echo "ERROR codex_api: failed to connect to websocket: HTTP error: 401 Unauthorized" >&2; exit 1 ;;
esac
STUB
printf '#!/usr/bin/env bash\nexit 0\n' > "$BIN/gh"
chmod +x "$BIN/claude" "$BIN/codex" "$BIN/gh"
export PATH="$BIN:$PATH" CODEX_BIN="$BIN/codex"

new_run() {
  local rd="$SANDBOX/run$1"
  mkdir -p "$rd/round1" "$SANDBOX/wt"
  printf 'RUN_DIR=%s\nWORKTREE=%s\nCLAUDE_MODEL=m\nCLAUDE_EFFORT=high\nPEER=codex\nPEER_MODEL=m\nPEER_EFFORT=high\nAGENT_TIMEOUT=60\n' \
    "$rd" "$SANDBOX/wt" > "$rd/config.env"
  echo "review" > "$rd/round1/claude.prompt.md"
  echo "review" > "$rd/round1/codex.prompt.md"
  echo "$rd"
}
status() { cat "$1/round1/$2.status" 2>/dev/null || echo "<none>"; }

RD=$(new_run 1); CODEX_MODE=ok "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "both reviewers ok → claude ok" "ok" "$(status "$RD" claude)"
check "both reviewers ok → codex ok" "ok" "$(status "$RD" codex)"
[[ $rc -eq 0 ]] && pass "both ok → run exits 0" || fail "both ok → run exits 0" "rc=$rc"

RD=$(new_run 2); CLAUDE_ARGS_OUT="$RD/claude.args" CODEX_MODE=credits "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "a non-zero codex exit is recorded, not lost to set -e" "3" "$(cat "$RD/round1/attempt-1/codex.exit" 2>/dev/null || echo '<none>')"
check "out of credits is named as the cause on the archived attempt" "out of credits" "$(cat "$RD/round1/attempt-1/codex.status" 2>/dev/null || echo '<none>')"
check "out of credits re-runs the peer as Claude Sonnet in the same round" \
  "ok — peer: sonnet/high (fallback: codex out of credits)" "$(status "$RD" codex)"
check "the fallback's answer is the peer's answer" '"findings": []' "$(cat "$RD/round1/codex.json" 2>/dev/null)"
grep -A1 -x -- --model "$RD/claude.args" | grep -qx sonnet && grep -A1 -x -- --effort "$RD/claude.args" | grep -qx high \
  && pass "the fallback runs sonnet at high effort" || fail "fallback model/effort" "$(tr '\n' ' ' < "$RD/claude.args")"
grep -qF "\"deny\":[\"Read(/$RD/round1/claude.*)\"]" "$RD/claude.args" \
  && pass "the fallback is denied the Claude side's files" || fail "fallback deny rule missing" "$(grep -F settings -A1 "$RD/claude.args")"
check "status names the fallback peer" "codex: ok — peer: sonnet/high" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"
[[ $rc -eq 0 ]] && pass "a round the fallback completed exits 0" || fail "a round the fallback completed exits 0" "rc=$rc"

RD=$(new_run 16); CLAUDE_FAIL_ON=sonnet CODEX_MODE=credits "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "a failed fallback is a failed peer, naming the fallback" "failed (exit 8): peer sonnet/high" "$(status "$RD" codex)"
[[ $rc -ne 0 ]] && pass "a failed fallback makes run exit non-zero" || fail "a failed fallback makes run exit non-zero"

RD=$(new_run 3); CLAUDE_ARGS_OUT="$RD/claude.args" CODEX_MODE=auth "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "a 401 is named as not logged in" "not logged in" "$(status "$RD" codex)"
! grep -qx sonnet "$RD/claude.args" && pass "only out of credits falls back" || fail "only out of credits falls back"
[[ $rc -ne 0 ]] && pass "a failed side makes run exit non-zero" || fail "a failed side makes run exit non-zero"

RD=$(new_run 60); CLAUDE_MODE=limit CODEX_MODE=model "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "a claude at its limit says so" "failed (exit 1): claude gave no valid answer: You have hit your weekly limit" "$(status "$RD" claude)"
check "a codex without the model says so" "failed (exit 1): codex says ERROR: The 'gpt-9' model is not supported" "$(status "$RD" codex)"
RD=$(new_run 61); echo AGENT_TIMEOUT=1 >> "$RD/config.env"; CLAUDE_HANG="$RD/claude.pid" "$BASH" "$SCRIPT" run --only claude "$RD" round1 findings >/dev/null 2>&1
check "a claude that ran out of time says so" "failed (exit 124): claude timed out after 1s" "$(status "$RD" claude)"

out=$(CODEX_ARGS_OUT="$SANDBOX/probe.args" CODEX_USED=97 "$BASH" "$SCRIPT" preflight --peer codex 2>&1); rc=$?
[[ $rc -eq 0 ]] && pass "preflight passes a codex without room (rounds fall back)" || fail "preflight passes a codex without room" "rc=$rc: $out"
check "preflight prints the live limit and names the fallback" "no room (5 hours 97% used); a round it refuses runs as sonnet/high" "$out"
[[ ! -e "$SANDBOX/probe.args" ]] && pass "and calls no model for it" || fail "and calls no model for it"
out=$(CODEX_MODE=auth "$BASH" "$SCRIPT" preflight --peer codex 2>&1); rc=$?
[[ $rc -ne 0 && "$out" == *"not logged in"* ]] && pass "preflight still fails a logged-out codex" || fail "preflight still fails a logged-out codex" "$out"
out=$(CODEX_MODE=auth "$BASH" "$SCRIPT" preflight 2>&1); rc=$?
[[ $rc -eq 0 && "$out" == *"prepare picks it"* ]] && pass "but only when codex is the named peer" || fail "but only when codex is the named peer" "rc=$rc: $out"

RD=$(new_run 4); RUN_DIR_UNDER_TEST="$RD" CODEX_MODE=rundir "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "reading only the run dir fails the evidence gate" "read no code" "$(status "$RD" codex)"
[[ ! -f "$RD/round1/codex.json" ]] && pass "a void codex answer is discarded" || fail "a void codex answer is discarded"

RD=$(new_run 5); CODEX_MODE=credits "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
claude_before=$(status "$RD" claude)
CODEX_MODE=ok "$BASH" "$SCRIPT" run --only codex "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "--only codex re-runs codex" "ok" "$(status "$RD" codex)"
check "--only codex leaves claude's result alone" "$claude_before" "$(status "$RD" claude)"
check "the failed attempt is archived, not overwritten" "out of credits" "$(cat "$RD/round1/attempt-1/codex.status" 2>/dev/null || echo '<none>')"
[[ $rc -eq 0 ]] && pass "--only re-run exits 0 once both sides are ok" || fail "--only re-run exits 0 once both sides are ok" "rc=$rc"

RD=$(new_run 30); CLAUDE_TURNS=2 "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "a claude that opened no file fails the evidence gate" "read no code" "$(status "$RD" claude)"
[[ $rc -ne 0 && ! -f "$RD/round1/claude.json" ]] && pass "a void claude answer is discarded" || fail "a void claude answer is discarded" "rc=$rc"
RD=$(new_run 34); CLAUDE_TURNS=3 CLAUDE_DENIED='[{"tool_name":"Bash"}]' "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "a claude whose only call was denied opened no file" "read no code" "$(status "$RD" claude)"
RD=$(new_run 31); CLAUDE_TURNS=2 CODEX_MODE=credits "$BASH" "$SCRIPT" run --only codex "$RD" round1 findings >/dev/null 2>&1
check "a fallback that opened no file fails the evidence gate" "read no code" "$(status "$RD" codex)"

RD=$(new_run 32); FALLBACK_SEEN="$RD/seen" CODEX_MODE=credits "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "the fallback starts while the claude side is still running" "ok" "$(status "$RD" claude)"

RD=$(new_run 33); CLAUDE_HANG="$RD/claude.pid" "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1 & run_pid=$!
for _ in $(seq 100); do [[ -s "$RD/claude.pid" ]] && break; sleep 0.1; done
check "status shows a live round as running" "claude: running" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"
out=$("$BASH" "$SCRIPT" run --only codex "$RD" round1 findings 2>&1); rc=$?
[[ $rc -ne 0 && "$out" == *"still going"* && ! -d "$RD/round1/attempt-1" ]] && pass "a second run of a live round is refused and touches nothing" \
  || fail "a second run of a live round is refused and touches nothing" "rc=$rc: $out"
kill -9 "$run_pid"; wait "$run_pid" 2>/dev/null
check "a side that outlives its killed run is still running" "claude: running" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"
side_pid=$(cat "$RD/round1/run.claude.pid" 2>/dev/null); [[ -z "$side_pid" ]] || kill -9 "$side_pid"
kill "$(cat "$RD/claude.pid")"
check "status shows a killed round as not running" "claude: NOT RUNNING" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"

for cmd in "" preflight prepare run status render comments anchors cleanup; do
  # shellcheck disable=SC2086
  out=$("$BASH" "$SCRIPT" $cmd --help 2>&1); rc=$?
  [[ $rc -eq 0 && "$out" == usage:* ]] || { fail "--help prints the usage: $cmd" "rc=$rc: $out"; continue; }
  pass "--help prints the usage: ${cmd:-no command}"
done

RD=$(new_run 6); rm "$RD/round1/claude.prompt.md"
CODEX_MODE=ok "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "a side with no prompt is skipped as an empty docket" "skipped" "$(status "$RD" claude)"
[[ $rc -eq 0 ]] && pass "an empty docket is not a failure" || fail "an empty docket is not a failure" "rc=$rc"

# later_round <n> <round>: a run dir whose round1 has both results and whose <round> has prompts.
later_round() { local rd; rd=$(new_run "$1"); mkdir -p "$rd/$2"; cp "$rd"/round1/*.prompt.md "$rd/$2/"; echo ok > "$rd/round1/codex.status"; echo "$rd"; }
RD=$(later_round 7 round3); CODEX_ARGS_OUT="$RD/args" CODEX_MODE=ok CODEX_ITEMS=9 "$BASH" "$SCRIPT" run "$RD" round3 verdicts >/dev/null 2>&1
check "one command for nine verdicts is flagged as low evidence" "low evidence" "$(cat "$RD/round3/codex.status")"
[[ -s "$RD/args" ]] && pass "codex itself answers round3, where its own blockers are" || fail "codex itself answers round3, where its own blockers are"
RD=$(later_round 40 round3); echo "ok — peer: sonnet/high (fallback: codex out of credits)" > "$RD/round1/codex.status"
CODEX_ARGS_OUT="$RD/args" "$BASH" "$SCRIPT" run "$RD" round3 verdicts >/dev/null 2>&1
check "but not when round1 fell back: those findings are Sonnet's" "ok — peer: sonnet/high (round1 fell back to it)" "$(cat "$RD/round3/codex.status")"
[[ ! -e "$RD/args" ]] && pass "and codex is not started for it" || fail "and codex is not started for it"
for round in "round2 verdicts" "comments_round comment-verdicts"; do
  RD=$(later_round "41${round%% *}" "${round%% *}")
  # shellcheck disable=SC2086
  CODEX_ARGS_OUT="$RD/args" CLAUDE_ARGS_OUT="$RD/claude.args" "$BASH" "$SCRIPT" run "$RD" $round >/dev/null 2>&1; rc=$?
  [[ $rc -eq 0 && ! -e "$RD/args" && -s "$RD/${round%% *}/codex.json" ]] && pass "Sonnet takes codex's place in ${round%% *}, under codex's file names" \
    || fail "Sonnet takes codex's place in ${round%% *}, under codex's file names" "rc=$rc $(cat "$RD/${round%% *}/codex.status")"
  check "and the status says so" "ok — peer: sonnet/high (codex runs only round1 and round3)" "$(cat "$RD/${round%% *}/codex.status")"
  check "denied the claude side's files" "Read(/$RD/${round%% *}/claude.*)" "$(cat "$RD/claude.args")"
done

RD=$(new_run 42); CODEX_ARGS_OUT="$RD/args" "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "codex runs without the user's skills list" "skills.include_instructions=false" "$(cat "$RD/args")"

echo "── dual_review.sh run: Sonnet as the planned peer ──"
RD=$(new_run 43); mv "$RD/round1/codex.prompt.md" "$RD/round1/sonnet.prompt.md"
printf 'PEER=sonnet\nPEER_MODEL=sonnet\nPEER_EFFORT=high\nPEER_WHY=%q\n' "9 changed lines (small)" >> "$RD/config.env"
out=$(CODEX_BIN="$RD/none" CODEX_ARGS_OUT="$RD/args" CLAUDE_ARGS_OUT="$RD/claude.args" "$BASH" "$SCRIPT" run "$RD" round1 findings 2>&1); rc=$?
[[ $rc -eq 0 && -s "$RD/round1/sonnet.json" && -s "$RD/round1/claude.json" && ! -e "$RD/args" ]] && pass "both sides run, and no codex is needed" || fail "both sides run, and no codex is needed" "rc=$rc: $out"
check "the run says which reviewer it was and why" "second reviewer: sonnet/high — 9 changed lines (small)" "$out"
check "it runs the run's peer model" "sonnet" "$(grep -A1 -x -- --model "$RD/claude.args")"
[[ $(grep -cF "Read(/$RD/round1/claude.*)" "$RD/claude.args") -eq 1 ]] && pass "and only it is denied the claude side's files" || fail "and only it is denied the claude side's files"
for flag in "--permission-mode dontAsk" "--strict-mcp-config" "--tools Read,Grep,Glob,Bash"; do
  [[ $(tr '\n' ' ' < "$RD/claude.args" | grep -oF -- "$flag" | wc -l) -eq 2 ]] && pass "both sides keep $flag" || fail "both sides keep $flag"
done

RD=$(new_run 9); CODEX_MODE=mention "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "a good review of code that mentions failure strings stays ok" "ok" "$(status "$RD" codex)"

RD=$(new_run 8); CODEX_MODE=ok CLAUDE_MODE=fail "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "a claude failure records its real exit code" "exit 7" "$(status "$RD" claude)"

RD=$(new_run 10); CLAUDE_PROMPT_OUT="$RD/sent.md" CODEX_MODE=ok "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "claude's prompt opens with the tools it may use" "**Tools in this run:** Read, Grep and Glob, and Bash only for \`git diff\`" "$(head -1 "$RD/sent.md" 2>/dev/null)"
check "the round's own prompt follows the tools note" "review" "$(tail -1 "$RD/sent.md" 2>/dev/null)"

RD=$(new_run 13); "$BASH" "$SCRIPT" run --only claude "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "--only claude on a fresh round records codex as skipped, not running" "skipped (--only claude)" "$(status "$RD" codex)"
check "status prints the skipped side as skipped" "codex: skipped (--only claude)" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"
[[ $rc -eq 0 ]] && pass "--only claude exits on claude alone" || fail "--only claude exits on claude alone" "rc=$rc"

RD=$(new_run 14); CODEX_MODE=auth "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
"$BASH" "$SCRIPT" run --only claude "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "--only claude replaces codex's stale failure with skipped" "skipped (--only claude)" "$(status "$RD" codex)"
[[ $rc -eq 0 ]] && pass "a stale failure on the skipped side does not fail the run" || fail "a stale failure on the skipped side does not fail the run" "rc=$rc"

RD=$(new_run 15); CODEX_MODE=ok "$BASH" "$SCRIPT" run --only codex "$RD" round1 findings >/dev/null 2>&1
CLAUDE_MODE=fail "$BASH" "$SCRIPT" run --only claude "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "--only claude keeps codex's ok result" "ok" "$(status "$RD" codex)"
[[ $rc -ne 0 ]] && pass "the side run this round still fails the run" || fail "the side run this round still fails the run" "rc=$rc"

RD=$(new_run 11); echo 'diff: <div style={{}} />' | tee "$RD/round1/claude.prompt.md" > "$RD/round1/codex.prompt.md"
CODEX_MODE=ok "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 ]] && pass "a diff's JSX {{}} is not an unfilled placeholder" || fail "a diff's JSX {{}} is not an unfilled placeholder" "rc=$rc"
RD=$(new_run 34); echo 'CC-1: the mail template renders {{USER_NAME}} and {{DOCKET}} unescaped' > "$RD/round1/claude.prompt.md"
CODEX_MODE=ok "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 ]] && pass "a finding that quotes a {{NAME}} is not an unfilled placeholder" || fail "a finding that quotes a {{NAME}} is not an unfilled placeholder" "rc=$rc"
RD=$(new_run 12); echo '{{DOCKET}}' > "$RD/round1/claude.prompt.md"
out=$(CODEX_MODE=ok "$BASH" "$SCRIPT" run "$RD" round1 findings 2>&1)
check "an unfilled placeholder still refuses the launch" "unfilled placeholders" "$out"

echo "── dual_review.sh run: agy as the peer ──"
# The agy stub prints stream-json like agy 1.5.29: step_update events per tool
# step, then one result event. AGY_MODE picks the behaviour.
cat > "$BIN/agy" <<'STUB'
#!/usr/bin/env bash
[[ -z "${AGY_ARGS_OUT:-}" ]] || printf '%s\n' "$@" > "$AGY_ARGS_OUT"
step() { printf '{"event":"step_update","step_update":{"step_index":%d,"state":"DONE","step_type":"tool","tool_name":"%s","tool_info":{"name":"%s","parameters":%s,"output":"%s"}}}\n' "$@"; }
result() { printf '{"event":"result","result":{"status":"%s","structured_output":{"summary":"s","findings":[]}}}\n' "$1"; }
case "${AGY_MODE:-ok}" in
  ok)     step 1 read_file read_file '{"Path":"/wt/src/app.py"}' "9 lines"
          step 2 run_command run_command '{"CommandLine":"git log -1"}' 'Command exited with code 0.'
          result SUCCESS ;;
  rundir) step 1 read_file read_file "{\"Path\":\"$RUN_DIR_UNDER_TEST/diff.patch\"}" "9 lines"
          step 2 run_command run_command '{"CommandLine":"cat src/app.py"}' 'Command exited with code 1.'
          result SUCCESS ;;
  quota)  echo "Error: RESOURCE_EXHAUSTED: quota exceeded" >&2; exit 1 ;;
  status) step 1 read_file read_file '{"Path":"/wt/src/app.py"}' "9 lines"; result ERROR ;;
esac
STUB
chmod +x "$BIN/agy"
new_agy_run() {
  local rd; rd=$(new_run "$1")
  sed -i.bak 's/^PEER=codex$/PEER=agy/' "$rd/config.env"  # BSD sed needs a suffix
  mv "$rd/round1/codex.prompt.md" "$rd/round1/agy.prompt.md"
  echo "$rd"
}

RD=$(new_agy_run 20); AGY_ARGS_OUT="$RD/args" AGY_MODE=ok "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1; rc=$?
check "agy reading the worktree → agy ok" "ok" "$(status "$RD" agy)"
[[ $rc -eq 0 ]] && pass "claude + agy ok → run exits 0" || fail "claude + agy ok → run exits 0" "rc=$rc"
check "agy's answer is taken from the result event" '"findings": []' "$(cat "$RD/round1/agy.json" 2>/dev/null)"
grep -qx -- --dangerously-skip-permissions "$RD/args" && ! grep -qx -- --sandbox "$RD/args" \
  && pass "agy runs with --dangerously-skip-permissions and no --sandbox" || fail "agy launch flags" "$(tr '\n' ' ' < "$RD/args")"
[[ ! -e "$RD/round1/codex.status" ]] && pass "an agy run never touches the codex side" || fail "an agy run never touches the codex side"

RD=$(new_agy_run 21); RUN_DIR_UNDER_TEST="$RD" AGY_MODE=rundir "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "agy reading only the run dir (and a failed command) fails the evidence gate" "read no code" "$(status "$RD" agy)"

RD=$(new_agy_run 22); AGY_MODE=quota "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "agy out of quota is named as the cause on the archived attempt" "out of quota" "$(cat "$RD/round1/attempt-1/agy.status" 2>/dev/null || echo '<none>')"
check "agy out of quota re-runs the peer as Claude Sonnet" "ok — peer: sonnet/high (fallback: agy out of credits)" "$(status "$RD" agy)"

RD=$(new_agy_run 23); AGY_MODE=status "$BASH" "$SCRIPT" run "$RD" round1 findings >/dev/null 2>&1
check "a non-SUCCESS agy turn is a failure" "status ERROR" "$(status "$RD" agy)"
AGY_MODE=ok "$BASH" "$SCRIPT" run --only agy "$RD" round1 findings >/dev/null 2>&1
check "--only agy re-runs agy" "ok" "$(status "$RD" agy)"
check "status names the agy side" "agy: ok" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"
out=$("$BASH" "$SCRIPT" run --only codex "$RD" round1 findings 2>&1)
check "--only codex is refused on an agy run" "--only takes claude or agy" "$out"
out=$(AGY_MODE=quota "$BASH" "$SCRIPT" preflight --peer agy 2>&1); rc=$?
[[ $rc -eq 0 && "$out" == *"out of quota"*"runs the peer as sonnet/high"* ]] && pass "preflight passes an agy out of quota" || fail "preflight passes an agy out of quota" "rc=$rc: $out"

echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
