#!/usr/bin/env bash
# `dual_review.sh render` fills a later-round brief. Hand-filled briefs broke two
# ways in real runs: a diff's JSX `{{ }}` was mangled by the substitution, and a
# placeholder left unfilled reached the reviewer as literal text.
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
SCRIPT="$PWD/skills/dual-agent-pr-review/scripts/dual_review.sh"
REFS="$PWD/skills/dual-agent-pr-review/references"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
export HOME="$SANDBOX"  # not the user's settings file

PASS=0; FAIL=0
pass() { PASS=$((PASS + 1)); printf "  PASS: %s\n" "$1"; }
fail() { FAIL=$((FAIL + 1)); printf "  FAIL: %s\n" "$1"; [[ -z "${2:-}" ]] || printf "       %s\n" "$2"; }
check() { local name="$1" want="$2" got="$3"; [[ "$got" == *"$want"* ]] && pass "$name" || fail "$name" "want *$want*, got: $got"; }

echo "── dual_review.sh render ──"

RD="$SANDBOX/run"; mkdir -p "$RD"
printf 'RUN_DIR=%s\nMERGE_BASE=mb123\n' "$RD" > "$RD/config.env"
printf '{"url":"https://example.test/pull/1","headRefName":"feat","headRefOid":"abc123"}' > "$RD/pr.json"

JSX='<div style={{ color: "red" }}>{{DOCKET}} ${HOME} a && b</div>'
jq -n --arg f "$JSX" '{SELF_FINDINGS: $f, OTHER_FINDINGS: "other", DOCKET: "- CX-1", PRIOR_EXCHANGE: "", ROUND: 2, MAX_ROUNDS: 3}' > "$SANDBOX/vals.json"
out=$("$BASH" "$SCRIPT" render "$REFS/reconciliation-brief.md" "$RD" --from "$SANDBOX/vals.json" \
  SELF_LABEL="Reviewer A" OTHER_LABEL="Reviewer B" 2>"$SANDBOX/err"); rc=$?
[[ $rc -eq 0 ]] && pass "a fully filled brief renders" || fail "a fully filled brief renders" "rc=$rc: $(cat "$SANDBOX/err")"
check "a value's JSX braces, \${VAR} and & are copied verbatim" "$JSX" "$out"
check "run facts come from the run dir" "feat @ abc123" "$out"
check "a numeric --from value is rendered" "Round 2 of 3" "$out"
check "KEY=VALUE arguments fill keys" "You are **Reviewer A**" "$out"
[[ "$out" != *"{{RUN_DIR}}"* && "$out" == *"$RD/diff.patch"* ]] && pass "every template key is substituted" || fail "every template key is substituted"

out=$("$BASH" "$SCRIPT" render "$REFS/reconciliation-brief.md" "$RD" --from "$SANDBOX/vals.json" SELF_LABEL=A 2>&1); rc=$?
[[ $rc -ne 0 ]] && pass "an unfilled placeholder fails the render" || fail "an unfilled placeholder fails the render" "rc=0"
check "the failure names the unfilled key" "{{OTHER_LABEL}}" "$out"
[[ "$out" != *"Round 2"* ]] && pass "a failed render prints no brief" || fail "a failed render prints no brief"

echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
