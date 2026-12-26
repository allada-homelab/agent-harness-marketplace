#!/usr/bin/env bash
# `dual_review.sh run` must report what actually happened to each reviewer.
#
# Every case here is a failure seen in real runs: a non-zero codex exit that
# surfaced as "exit ?" (the launch subshell inherited set -e), an exhausted or
# logged-out account reported as "read no files", a codex that only ever read
# the run dir passing the evidence gate, and a one-side re-run that wiped the
# other side's result. `claude` and `codex` are stubs on PATH; CODEX_MODE picks
# the codex behaviour. Each run has the sides opus and codex and the reserve sonnet,
# which takes the round of a side that is out of quota: CLAUDE_ARGS_OUT and
# CLAUDE_FAIL_ON observe it.
set -uo pipefail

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
[[ "$1" != auth ]] || { echo "{\"loggedIn\": ${CLAUDE_LOGGED_IN:-true}}"; exit 0; }
[[ -z "${CLAUDE_PROMPT_OUT:-}" ]] || printf '%s' "$2" > "$CLAUDE_PROMPT_OUT"
if [[ -n "${CLAUDE_ARGS_OUT:-}" ]]; then  # both sides write here at the same time, and mkdir is no lock on Ubuntu 26.04: two can win it
  until (set -C; : > "$CLAUDE_ARGS_OUT.lock") 2>/dev/null; do sleep 0.1; done
  printf '%s\n' "$@" >> "$CLAUDE_ARGS_OUT"; rm "$CLAUDE_ARGS_OUT.lock"
fi
if [[ -n "${CLAUDE_SAYS:-}" && " $* " == *" ${CLAUDE_SAYS_ON:---model} "* ]]; then
  printf '{"type":"result","subtype":"success","is_error":true,"num_turns":1,"result":"%s"}\n' "$CLAUDE_SAYS"; exit 1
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

CODEX_SIDE='{"name": "codex", "tool": "codex", "model": "m", "effort": "high", "first_review_only": true}'
SONNET='{"name": "sonnet", "tool": "claude", "model": "sonnet", "effort": "high"}'
# new_run <n> [<second side> [<reserve>]]: a run folder with the prompts of round1.
new_run() {
  local rd="$SANDBOX/run$1" second="${2:-$CODEX_SIDE}" reserve="${3:-$SONNET}"
  mkdir -p "$rd/round1" "$SANDBOX/wt"
  printf 'RUN_DIR=%s\nWORKTREE=%s\nAGENT_TIMEOUT=60\n' "$rd" "$SANDBOX/wt" > "$rd/config.env"
  jq -n --argjson second "$second" --argjson reserve "$reserve" \
    '{sides: [{name: "opus", tool: "claude", model: "m", effort: "high"}, $second], reserve: $reserve, skipped: []}' > "$rd/reviewers.json"
  echo "review" | tee "$rd/round1/opus.prompt.md" > "$rd/round1/$(jq -r .name <<<"$second").prompt.md"
  echo "$rd"
}
# run_ <run dir> [<side>...]: round1, by both sides when none is named.
run_() {
  local rd="$1"; shift
  # shellcheck disable=SC2046
  [[ $# -gt 0 ]] || set -- $(jq -r '.sides[].name' "$rd/reviewers.json")
  "$BASH" "$SCRIPT" run "$rd" round1 findings "$@"
}
status() { cat "$1/round1/$2.status" 2>/dev/null || echo "<none>"; }

RD=$(new_run 1); run_ "$RD" >/dev/null 2>&1; rc=$?
check "both reviewers ok → opus ok" "ok" "$(status "$RD" opus)"
check "both reviewers ok → codex ok" "ok" "$(status "$RD" codex)"
[[ $rc -eq 0 ]] && pass "both ok → run exits 0" || fail "both ok → run exits 0" "rc=$rc"

RD=$(new_run 2); CLAUDE_ARGS_OUT="$RD/claude.args" CODEX_MODE=credits run_ "$RD" >/dev/null 2>&1; rc=$?
check "a non-zero codex exit is recorded, not lost to set -e" "3" "$(cat "$RD/round1/attempt-1/codex.exit" 2>/dev/null || echo '<none>')"
check "out of quota is named as the cause on the archived attempt" "failed (exit 3): out of quota: the codex account" "$(cat "$RD/round1/attempt-1/codex.status" 2>/dev/null || echo '<none>')"
check "the reserve takes the same round" "ok — by sonnet, sonnet/high: codex is out of quota" "$(status "$RD" codex)"
check "its answer is the answer of the side" '"findings": []' "$(cat "$RD/round1/codex.json" 2>/dev/null)"
grep -A1 -x -- --model "$RD/claude.args" | grep -qx sonnet && grep -A1 -x -- --effort "$RD/claude.args" | grep -qx high \
  && pass "the reserve runs with its own model and effort" || fail "the reserve's model and effort" "$(tr '\n' ' ' < "$RD/claude.args")"
for other in opus codex; do
  grep -qF "\"deny\":[\"Read(/$RD/round1*/$other.*)\"]" "$RD/claude.args" \
    && pass "no Claude reviewer may read the other side's files ($other)" || fail "no deny rule for $other" "$(grep -F deny "$RD/claude.args")"
done
check "status names the reserve" "codex: ok — by sonnet" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"
[[ $rc -eq 0 ]] && pass "a round the reserve completed exits 0" || fail "a round the reserve completed exits 0" "rc=$rc"

RD=$(new_run 16); CLAUDE_FAIL_ON=sonnet CODEX_MODE=credits run_ "$RD" >/dev/null 2>&1; rc=$?
check "a reserve that fails is a failed side, naming the reserve" "failed (exit 8): sonnet, because codex is out of quota: claude gave no valid answer" "$(status "$RD" codex)"
[[ $rc -ne 0 ]] && pass "and makes run exit non-zero" || fail "and makes run exit non-zero"

RD=$(new_run 17 "$CODEX_SIDE" null); CODEX_MODE=credits run_ "$RD" >/dev/null 2>&1
check "without a reserve the side stays failed, as out of quota" "failed (exit 3): out of quota: " "$(status "$RD" codex)"

RD=$(new_run 18); CLAUDE_SAYS="You've hit your weekly limit · resets Dec 29, 4am" CLAUDE_SAYS_ON=m CODEX_MODE=credits run_ "$RD" >/dev/null 2>&1; rc=$?
[[ $rc -ne 0 && $(cat "$RD"/round1/{opus,codex}.status | grep -c "^ok — by sonnet") -eq 1 ]] && pass "one reserve does not answer for both sides" \
  || fail "one reserve does not answer for both sides" "$(cat "$RD"/round1/*.status)"

RD=$(new_run 3); CLAUDE_ARGS_OUT="$RD/claude.args" CODEX_MODE=auth run_ "$RD" >/dev/null 2>&1; rc=$?
check "a 401 is named as not logged in" "not logged in" "$(status "$RD" codex)"
! grep -qx sonnet "$RD/claude.args" && pass "the reserve steps in only for an empty account" || fail "the reserve steps in only for an empty account"
[[ $rc -ne 0 ]] && pass "a failed side makes run exit non-zero" || fail "a failed side makes run exit non-zero"

# What Claude Code really printed when an account was empty, or signed out.
n=60; while IFS= read -r said; do
  n=$((n + 1)); RD=$(new_run $n); CLAUDE_SAYS="$said" CLAUDE_SAYS_ON=m run_ "$RD" opus >/dev/null 2>&1
  check "a claude that says '$said' is out of quota" "ok — by sonnet, sonnet/high: opus is out of quota" "$(status "$RD" opus)"
done <<'SAID'
You've hit your 5-hour limit · resets 3am (America/New_York)
You've hit your session limit · resets 9pm
You've hit your Fable limit · resets Dec 29, 4am. /model to switch models.
API Error: 400 You have reached your specified API usage limits. You will regain access on 2027-01-01
SAID
RD=$(new_run 70); CLAUDE_SAYS="Login expired · Please run /login" CODEX_MODE=model run_ "$RD" >/dev/null 2>&1
check "a claude that is signed out says so, and nobody takes over" "failed (exit 1): claude gave no valid answer: Login expired" "$(status "$RD" opus)"
check "a codex without the model says so" "failed (exit 1): codex says ERROR: The 'gpt-9' model is not supported" "$(status "$RD" codex)"
RD=$(new_run 71); echo AGENT_TIMEOUT=1 >> "$RD/config.env"; CLAUDE_HANG="$RD/claude.pid" run_ "$RD" opus >/dev/null 2>&1
check "a claude that ran out of time says so" "failed (exit 124): claude timed out after 1s" "$(status "$RD" opus)"

RD=$(new_run 4); RUN_DIR_UNDER_TEST="$RD" CODEX_MODE=rundir run_ "$RD" >/dev/null 2>&1
check "reading only the run dir fails the evidence gate" "read no code" "$(status "$RD" codex)"
[[ ! -f "$RD/round1/codex.json" ]] && pass "a void codex answer is discarded" || fail "a void codex answer is discarded"

RD=$(new_run 5); CODEX_MODE=auth run_ "$RD" >/dev/null 2>&1
opus_before=$(cat "$RD/round1/opus.raw.json")
run_ "$RD" codex >/dev/null 2>&1; rc=$?
check "one side alone is run again" "ok" "$(status "$RD" codex)"
[[ "$opus_before" == "$(cat "$RD/round1/opus.raw.json")" && ! -e "$RD/round1/attempt-1/opus.status" ]] && pass "and the other side's result stays" || fail "and the other side's result stays"
check "the failed attempt is archived, not overwritten" "not logged in" "$(cat "$RD/round1/attempt-1/codex.status" 2>/dev/null || echo '<none>')"
[[ $rc -eq 0 ]] && pass "and the run exits 0" || fail "and the run exits 0" "rc=$rc"

RD=$(new_run 30); CLAUDE_TURNS=2 run_ "$RD" >/dev/null 2>&1; rc=$?
check "a claude that opened no file fails the evidence gate" "read no code" "$(status "$RD" opus)"
[[ $rc -ne 0 && ! -f "$RD/round1/opus.json" ]] && pass "a void claude answer is discarded" || fail "a void claude answer is discarded" "rc=$rc"
RD=$(new_run 34); CLAUDE_TURNS=3 CLAUDE_DENIED='[{"tool_name":"Bash"}]' run_ "$RD" >/dev/null 2>&1
check "a claude whose only call was denied opened no file" "read no code" "$(status "$RD" opus)"
RD=$(new_run 31); CLAUDE_TURNS=2 CODEX_MODE=credits run_ "$RD" codex >/dev/null 2>&1
check "a reserve that opened no file fails the evidence gate" "read no code" "$(status "$RD" codex)"

RD=$(new_run 32); FALLBACK_SEEN="$RD/seen" CODEX_MODE=credits run_ "$RD" >/dev/null 2>&1
check "the reserve starts while the other side is still running" "ok" "$(status "$RD" opus)"

RD=$(new_run 33); CLAUDE_HANG="$RD/claude.pid" "$BASH" "$SCRIPT" run "$RD" round1 findings opus codex >/dev/null 2>&1 & run_pid=$!
for _ in $(seq 100); do [[ -s "$RD/claude.pid" ]] && break; sleep 0.1; done
check "status shows a live round as running" "opus: running" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"
out=$(run_ "$RD" codex 2>&1); rc=$?
[[ $rc -ne 0 && "$out" == *"still going"* && ! -d "$RD/round1/attempt-1" ]] && pass "a second run of a live round is refused and touches nothing" \
  || fail "a second run of a live round is refused and touches nothing" "rc=$rc: $out"
kill -9 "$run_pid"; wait "$run_pid" 2>/dev/null
check "a side that outlives its killed run is still running" "opus: running" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"
side_pid=$(cat "$RD/round1/run.opus.pid" 2>/dev/null); [[ -z "$side_pid" ]] || kill -9 "$side_pid"
kill "$(cat "$RD/claude.pid")"
check "status shows a killed round as not running" "opus: NOT RUNNING" "$("$BASH" "$SCRIPT" status "$RD" round1 2>&1)"

for cmd in "" ready prepare run status render comments anchors cleanup; do
  # shellcheck disable=SC2086
  out=$("$BASH" "$SCRIPT" $cmd --help 2>&1); rc=$?
  [[ $rc -eq 0 && "$out" == usage:* ]] || { fail "--help prints the usage: $cmd" "rc=$rc: $out"; continue; }
  pass "--help prints the usage: ${cmd:-no command}"
done

RD=$(new_run 6); rm "$RD/round1/opus.prompt.md"
out=$(run_ "$RD" 2>&1); rc=$?
[[ $rc -ne 0 && "$out" == *"opus has no prompt"* && "$(status "$RD" codex)" == "<none>" ]] && pass "a side without a prompt starts nobody" || fail "a side without a prompt starts nobody" "rc=$rc: $out"
out=$(run_ "$RD" sonnet 2>&1); check "the reserve is started only in the place of a side" "sonnet has no prompt" "$out"
out=$(run_ "$RD" agy 2>&1); check "a reviewer of another run is refused" "agy is no reviewer of this run" "$out"

# later_round <n> <round>: a run dir whose round1 has both results and whose <round> has prompts.
later_round() { local rd; rd=$(new_run "$1" "${@:3}"); mkdir -p "$rd/$2"; cp "$rd"/round1/*.prompt.md "$rd/$2/"; echo ok > "$rd/round1/codex.status"; echo "$rd"; }
RD=$(later_round 7 round3); CODEX_ARGS_OUT="$RD/args" CODEX_ITEMS=9 "$BASH" "$SCRIPT" run "$RD" round3 verdicts opus codex >/dev/null 2>&1
check "one command for nine verdicts is flagged as low evidence" "low evidence" "$(cat "$RD/round3/codex.status")"
[[ -s "$RD/args" ]] && pass "codex itself answers round3, where its own blockers are" || fail "codex itself answers round3, where its own blockers are"
RD=$(later_round 40 round3); echo "ok — by sonnet, sonnet/high: codex is out of quota" > "$RD/round1/codex.status"
CODEX_ARGS_OUT="$RD/args" "$BASH" "$SCRIPT" run "$RD" round3 verdicts opus codex >/dev/null 2>&1
check "but not when the reserve did round1: those findings are the reserve's" "ok — by sonnet, sonnet/high: it did round1 too" "$(cat "$RD/round3/codex.status")"
[[ ! -e "$RD/args" ]] && pass "and codex is not started for it" || fail "and codex is not started for it"
for round in "round2 verdicts" "comments_round comment-verdicts"; do
  RD=$(later_round "41${round%% *}" "${round%% *}")
  # shellcheck disable=SC2086
  CODEX_ARGS_OUT="$RD/args" "$BASH" "$SCRIPT" run "$RD" $round opus codex >/dev/null 2>&1; rc=$?
  [[ $rc -eq 0 && ! -e "$RD/args" && -s "$RD/${round%% *}/codex.json" ]] && pass "the reserve takes the ${round%% *} of one that reads only first reviews" \
    || fail "the reserve takes the ${round%% *} of one that reads only first reviews" "rc=$rc $(cat "$RD/${round%% *}/codex.status")"
  check "and the status says so" "ok — by sonnet, sonnet/high: codex runs only round1 and round3" "$(cat "$RD/${round%% *}/codex.status")"
done
RD=$(later_round 43 round2 "$CODEX_SIDE" null); CODEX_ARGS_OUT="$RD/args" "$BASH" "$SCRIPT" run "$RD" round2 verdicts opus codex >/dev/null 2>&1
[[ -s "$RD/args" ]] && check "without a reserve it takes every round itself" "ok" "$(cat "$RD/round2/codex.status")" || fail "without a reserve it takes every round itself"
RD=$(later_round 44 round2 "$(jq -c '.first_review_only = false' <<<"$CODEX_SIDE")"); CODEX_ARGS_OUT="$RD/args" "$BASH" "$SCRIPT" run "$RD" round2 verdicts opus codex >/dev/null 2>&1
[[ -s "$RD/args" ]] && pass "so does one that reads more than first reviews" || fail "so does one that reads more than first reviews"

RD=$(new_run 42 "$CODEX_SIDE" null); jq '.sides[0] = (.sides[1] + {name: "codex-2"})' "$RD/reviewers.json" > "$RD/new" && mv "$RD/new" "$RD/reviewers.json"
echo review > "$RD/round1/codex-2.prompt.md"; CODEX_ARGS_OUT="$RD/args" run_ "$RD" >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 && -s "$RD/round1/codex.json" && -s "$RD/round1/codex-2.json" ]] && pass "Claude need not be one of the two, and one tool can be both" || fail "Claude need not be one of the two, and one tool can be both" "$(cat "$RD"/round1/*.status)"
check "codex runs without the user's skills list" "skills.include_instructions=false" "$(cat "$RD/args")"

RD=$(new_run 45 "$SONNET" null)
CODEX_BIN="$RD/none" CLAUDE_ARGS_OUT="$RD/claude.args" run_ "$RD" >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 && -s "$RD/round1/sonnet.json" && -s "$RD/round1/opus.json" ]] && pass "two Claude models review, and no codex is needed" || fail "two Claude models review, and no codex is needed" "rc=$rc"
for flag in "--permission-mode dontAsk" "--strict-mcp-config" "--tools Read,Grep,Glob,Bash"; do
  [[ $(tr '\n' ' ' < "$RD/claude.args" | grep -oF -- "$flag" | wc -l) -eq 2 ]] && pass "both sides keep $flag" || fail "both sides keep $flag"
done
RD=$(new_run 46); jq 'del(.sides[1]) | .reserve = null' "$RD/reviewers.json" > "$RD/new" && mv "$RD/new" "$RD/reviewers.json"
CLAUDE_ARGS_OUT="$RD/claude.args" run_ "$RD" >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 && "$("$BASH" "$SCRIPT" status "$RD" round1)" == "opus: ok" ]] && pass "one reviewer can review alone" || fail "one reviewer can review alone" "rc=$rc"

RD=$(new_run 9); CODEX_MODE=mention run_ "$RD" >/dev/null 2>&1
check "a good review of code that mentions failure strings stays ok" "ok" "$(status "$RD" codex)"

RD=$(new_run 8); CLAUDE_MODE=fail run_ "$RD" >/dev/null 2>&1
check "a claude failure records its real exit code" "exit 7" "$(status "$RD" opus)"

RD=$(new_run 10); CLAUDE_PROMPT_OUT="$RD/sent.md" run_ "$RD" >/dev/null 2>&1
check "claude's prompt opens with the tools it may use" "**Tools in this run:** Read, Grep and Glob, and Bash only for \`git diff\`" "$(head -1 "$RD/sent.md" 2>/dev/null)"
check "the round's own prompt follows the tools note" "review" "$(tail -1 "$RD/sent.md" 2>/dev/null)"

RD=$(new_run 11); echo 'diff: <div style={{}} />' | tee "$RD/round1/opus.prompt.md" > "$RD/round1/codex.prompt.md"
run_ "$RD" >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 ]] && pass "a diff's JSX {{}} is not an unfilled placeholder" || fail "a diff's JSX {{}} is not an unfilled placeholder" "rc=$rc"
RD=$(new_run 35); echo 'A-1: the mail template renders {{USER_NAME}} and {{DOCKET}} unescaped' > "$RD/round1/opus.prompt.md"
run_ "$RD" >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 ]] && pass "a finding that quotes a {{NAME}} is not an unfilled placeholder" || fail "a finding that quotes a {{NAME}} is not an unfilled placeholder" "rc=$rc"
RD=$(new_run 12); echo '{{DOCKET}}' > "$RD/round1/opus.prompt.md"
out=$(run_ "$RD" 2>&1)
check "an unfilled placeholder still refuses the launch" "unfilled placeholders" "$out"

echo "── dual_review.sh run: agy as a side ──"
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
  hello)  echo '{"event":"result","result":{"status":"SUCCESS","response":"OK"}}' ;;
  quota)  echo "Error: RESOURCE_EXHAUSTED: quota exceeded" >&2; exit 1 ;;
  status) step 1 read_file read_file '{"Path":"/wt/src/app.py"}' "9 lines"; result ERROR ;;
esac
STUB
chmod +x "$BIN/agy"
new_agy_run() { new_run "$1" '{"name": "agy", "tool": "agy", "model": "m"}'; }

RD=$(new_agy_run 20); AGY_ARGS_OUT="$RD/args" AGY_MODE=ok run_ "$RD" >/dev/null 2>&1; rc=$?
check "agy reading the worktree → agy ok" "ok" "$(status "$RD" agy)"
[[ $rc -eq 0 ]] && pass "opus + agy ok → run exits 0" || fail "opus + agy ok → run exits 0" "rc=$rc"
check "agy's answer is taken from the result event" '"findings": []' "$(cat "$RD/round1/agy.json" 2>/dev/null)"
grep -qx -- --dangerously-skip-permissions "$RD/args" && ! grep -qx -- --sandbox "$RD/args" \
  && pass "agy runs with --dangerously-skip-permissions and no --sandbox" || fail "agy launch flags" "$(tr '\n' ' ' < "$RD/args")"
! grep -qx -- --effort "$RD/args" && pass "an effort that is not set is not passed" || fail "an effort that is not set is not passed"

RD=$(new_agy_run 21); RUN_DIR_UNDER_TEST="$RD" AGY_MODE=rundir run_ "$RD" >/dev/null 2>&1
check "agy reading only the run dir (and a failed command) fails the evidence gate" "read no code" "$(status "$RD" agy)"

RD=$(new_agy_run 22); AGY_MODE=quota run_ "$RD" >/dev/null 2>&1
check "agy out of quota is named as the cause on the archived attempt" "out of quota" "$(cat "$RD/round1/attempt-1/agy.status" 2>/dev/null || echo '<none>')"
check "and the reserve takes over" "ok — by sonnet, sonnet/high: agy is out of quota" "$(status "$RD" agy)"

RD=$(new_agy_run 23); AGY_MODE=status run_ "$RD" >/dev/null 2>&1
check "a non-SUCCESS agy turn is a failure" "status ERROR" "$(status "$RD" agy)"

echo "── dual_review.sh run: pi as a side ──"
# The pi stub prints the events of pi 1.10.0, which ends with 0 also when it failed. PI_MODE picks the behaviour.
cat > "$BIN/pi" <<'STUB'
#!/usr/bin/env bash
[[ -z "${PI_ARGS_OUT:-}" ]] || printf '%s\n' "$@" >> "$PI_ARGS_OUT"
end() { jq -nc --arg text "$1" --arg stop "$2" --arg error "$3" '{type: "message_end", message: ({role: "assistant", content: [{type: "text", text: $text}], stopReason: $stop} + if $error == "" then {} else {errorMessage: $error} end)}'; }
read_() { jq -nc --arg path "$1" '{type: "tool_execution_start", toolCallId: $path, toolName: "read", args: {path: $path}}, {type: "tool_execution_end", toolCallId: $path, isError: ($path == "gone.py")}'; }
good=$'{"summary": "one\342\200\250two", "findings": []}'  # with a line separator, U+2028, which JSON leaves as it is
case "${PI_MODE:-ok} $*" in
  *"Reply with the single word OK"*) if [[ ${PI_MODE:-ok} == ok ]]; then end OK stop ""; else end "" error "$PI_MODE"; fi ;;
  *"Another run gave the answer below"*)
    case $PI_MODE in mended) end "$good" stop "" ;; worse) end "Sorry." stop "" ;; empty) end "" error "429: wait" ;; esac ;;
  ok*)     read_ src/app.py; end '{}' stop ""; end "In \`f() {}\` I found nothing: $good" stop ""; printf '{"type": "mess' ;;
  cut*)    read_ src/app.py; end "$good" stop ""; end "$good" length "" ;;
  rundir*) read_ "$RUN_DIR_UNDER_TEST/diff.patch"; read_ gone.py; end "$good" stop "" ;;
  mended*|worse*|empty*) read_ src/app.py; end '{"findings": []}' stop ""; printf '{"type": "mess' ;;
  *)       end "" error "$PI_MODE" ;;
esac
STUB
chmod +x "$BIN/pi"
new_pi_run() { new_run "$1" '{"name": "local", "tool": "pi", "model": "server/m", "effort": "high"}'; }

RD=$(new_pi_run 40); PI_ARGS_OUT="$RD/args" run_ "$RD" >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 ]] && check "pi reading the worktree → ok" "ok" "$(status "$RD" local)"
check "its answer is taken out of the sentence around it, whole" "one"$'\342\200\250'"two" "$(jq -r .summary "$RD/round1/local.json" 2>/dev/null)"
grep -A1 -x -- --tools "$RD/args" | grep -qx "read,grep,find,ls" && grep -qx -- --no-extensions "$RD/args" && grep -qx -- --no-approve "$RD/args" \
  && pass "pi gets the reading tools only, and nothing of the PR's own set-up" || fail "pi launch flags" "$(tr '\n' ' ' < "$RD/args")"

RD=$(new_pi_run 41); RUN_DIR_UNDER_TEST="$RD" PI_MODE=rundir run_ "$RD" >/dev/null 2>&1
check "pi reading only the run dir (and a failed read) fails the evidence gate" "read no code" "$(status "$RD" local)"

RD=$(new_pi_run 42); PI_ARGS_OUT="$RD/args" PI_MODE=mended run_ "$RD" >/dev/null 2>&1
check "an answer in the wrong form is mended" "ok" "$(status "$RD" local)"
check "and what was wrong is said" "the answer.summary is missing" "$(cat "$RD/args")"

RD=$(new_pi_run 43); PI_ARGS_OUT="$RD/args" PI_MODE=worse run_ "$RD" >/dev/null 2>&1
check "it goes back once" "1" "$(grep -c "^Another run gave" "$RD/args")"
check "and then the side has failed" "failed (exit 0): pi gave no valid answer" "$(status "$RD" local)"

RD=$(new_pi_run 45); PI_MODE=empty run_ "$RD" >/dev/null 2>&1
check "a server that gives no more at the second try is out of quota too" "ok — by sonnet, sonnet/high: local is out of quota" "$(status "$RD" local)"

RD=$(new_pi_run 46); PI_ARGS_OUT="$RD/args" PI_MODE=cut run_ "$RD" >/dev/null 2>&1
check "an answer that was cut off is none, and does not go back" "pi says it stopped at: length; 0" "$(status "$RD" local | sed 's/.*: pi/pi/'); $(grep -c "^Another run gave" "$RD/args")"

RD=$(new_pi_run 44); PI_MODE='429: {"message":"wait"}' run_ "$RD" >/dev/null 2>&1
check "a pi whose server gives no more is out of quota, and the reserve takes over" "ok — by sonnet, sonnet/high: local is out of quota" "$(status "$RD" local)"

echo "── dual_review.sh ready: can a tool review here now? ──"
# ready <tool> [VAR=value]...: sets out and rc.
ready() { local tool="$1"; shift; out=$(env "$@" "$BASH" "$SCRIPT" ready "$tool" m 2>&1); rc=$?; }
ready claude; [[ $rc -eq 0 && "$out" == "it can only read"* ]] && pass "a claude that is signed in" || fail "a claude that is signed in" "rc=$rc: $out"
ready claude CLAUDE_LOGGED_IN=false; [[ $rc -eq 1 && "$out" == *"claude auth login"* ]] && pass "one that is not says how" || fail "one that is not says how" "rc=$rc: $out"
ready codex CODEX_USED=90; [[ $rc -eq 0 && "$out" == *"Codex limit: 5 hours 90% used"* ]] && pass "a codex with room says how much" || fail "a codex with room says how much" "rc=$rc: $out"
ready codex CODEX_USED=97 CODEX_ARGS_OUT="$SANDBOX/probe.args"; [[ $rc -eq 2 && "$out" == *"no room: 5 hours 97% used"* ]] && pass "one without room is told from one that cannot work" || fail "one without room is told from one that cannot work" "rc=$rc: $out"
[[ ! -e "$SANDBOX/probe.args" ]] && pass "and no model is called to find out" || fail "and no model is called to find out"
ready codex CODEX_MODE=auth; [[ $rc -eq 1 && "$out" == *"not logged in"* ]] && pass "a codex that is signed out" || fail "a codex that is signed out" "rc=$rc: $out"
ready agy AGY_MODE=quota; [[ $rc -eq 2 && "$out" == *"out of quota"* ]] && pass "an agy out of quota" || fail "an agy out of quota" "rc=$rc: $out"
ready agy AGY_MODE=hello; [[ $rc -eq 0 && "$out" == *"NOTHING CONFINES IT"* ]] && pass "an agy that answers is ready, with the warning that nothing confines it" || fail "an agy that answers is ready" "rc=$rc: $out"
ready pi; [[ $rc -eq 0 && "$out" == "it can only read"* ]] && pass "a pi whose server answers" || fail "a pi whose server answers" "rc=$rc: $out"
ready pi PI_MODE=$'429 <html>\n<h1>Too Many Requests</h1>\n</html>\n'; [[ $rc -eq 2 && "$out" == *"out of quota: pi says 429 <html> <h1>Too Many"* ]] && pass "a pi out of quota, told by a page of several lines" || fail "a pi out of quota, told by a page of several lines" "rc=$rc: $out"
ready pi PI_MODE="Connection error.: connect ECONNREFUSED"; [[ $rc -eq 1 && "$out" == *"pi says Connection error"* ]] && pass "a pi whose server is off, whatever keys it has" || fail "a pi whose server is off" "rc=$rc: $out"
ready agy AGY_BIN="$SANDBOX/none"; [[ $rc -eq 1 ]] && pass "an agy that is not there" || fail "an agy that is not there" "rc=$rc: $out"

echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
