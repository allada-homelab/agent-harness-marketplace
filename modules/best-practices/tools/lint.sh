#!/usr/bin/env bash
# lint.sh — enforce best-practices library conventions.
#
# Checks:
#   1. Rule ID format            ^[A-Z]{2,7}-[0-9]{3,}$
#   2. Rule ID uniqueness        no duplicate (PREFIX, number) within a skill;
#                                cross-skill rule-ID and prefix collisions warn
#   3. Orphaned entries          ## RULE-NNN headers must be "- **RULE-NNN**" in SKILL.md index
#   4. Missing entries           SKILL.md index entries must have ## RULE-NNN in references/
#   5. Dead local links          [text](relative-path) must resolve
#   6. Frontmatter               name matches dir + description present; third-person & length >=80 warn
#   7. Requires. syntax          "**Requires.** python>=3.15[, ...]" directly under its heading
#   8. Requires. agreement       index suffix "_(requires ...)_" matches the reference line
#   9. Applicability tags        every index "_(when: <tag>)_" is in ## Applicability and precedes _(requires ...)_
#  10. Four-part rule body       every ## RULE-NNN has **What.**, **Why.**, **How.**, **When NOT to apply.**
#
# Exits non-zero on any failure. Run from any cwd.
#
# Usage:
#   tools/lint.sh             # check everything
#   tools/lint.sh --skill X   # check only one skill (by directory name)

set -uo pipefail

TOOLS_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_ROOT="$(dirname "$TOOLS_DIR")"
SKILLS_ROOT="${PLUGIN_ROOT}/skills"

ONLY_SKILL=""
if [[ ${1:-} == "--skill" ]]; then
  ONLY_SKILL="${2:-}"
  if [[ -z "$ONLY_SKILL" ]]; then
    echo "usage: $0 [--skill <name>]" >&2
    exit 2
  fi
fi

# Color output if attached to a TTY.
if [[ -t 1 ]]; then
  RED=$'\033[31m'
  YEL=$'\033[33m'
  GRN=$'\033[32m'
  CYAN=$'\033[36m'
  RESET=$'\033[0m'
else
  RED=""; YEL=""; GRN=""; CYAN=""; RESET=""
fi

errors=0
warnings=0

err() { printf "%s[ERROR]%s %s\n" "$RED" "$RESET" "$*" >&2; errors=$((errors + 1)); }
warn() { printf "%s[WARN]%s %s\n" "$YEL" "$RESET" "$*" >&2; warnings=$((warnings + 1)); }
ok() { printf "%s[ OK ]%s %s\n" "$GRN" "$RESET" "$*"; }
info() { printf "%s[info]%s %s\n" "$CYAN" "$RESET" "$*"; }

# strip_fences <file> — emit file contents with fenced code blocks (```…```)
# elided. Necessary because example snippets inside SKILL.md / references
# can contain rule-shaped placeholders and dead "link" patterns that must
# not be linted as live content.
strip_fences() {
  awk '
    /^```/ { in_block = !in_block; next }
    !in_block { print }
  ' "$1"
}

# Enumerate skills.
shopt -s nullglob
skills=()
for d in "$SKILLS_ROOT"/*/; do
  name="$(basename "$d")"
  if [[ -n "$ONLY_SKILL" && "$name" != "$ONLY_SKILL" ]]; then
    continue
  fi
  skills+=("$d")
done

if [[ ${#skills[@]} -eq 0 ]]; then
  err "no skills found under $SKILLS_ROOT"
  exit 1
fi

# Track all rule IDs and prefixes across the entire library for cross-skill
# collision detection (warning only — same prefix in two skills is suspicious
# but allowed if intentional).
declare -A all_rule_ids_seen=()
declare -A all_prefixes_seen=()

refs_tmp="$(mktemp)"
trap 'rm -f "$refs_tmp"' EXIT

for skill_dir in "${skills[@]}"; do
  skill_name="$(basename "$skill_dir")"
  skill_file="${skill_dir}SKILL.md"
  : > "$refs_tmp"
  info "checking ${skill_name}"

  if [[ ! -f "$skill_file" ]]; then
    err "${skill_name}: SKILL.md missing"
    continue
  fi

  # ---- 6. Frontmatter checks ----
  if ! head -n 1 "$skill_file" | grep -q '^---$'; then
    err "${skill_name}: SKILL.md must start with YAML frontmatter (---)"
  fi

  # Extract frontmatter block (between first two --- lines).
  frontmatter="$(awk '/^---$/{c++; next} c==1' "$skill_file")"

  if ! grep -q "^name: ${skill_name}$" <<< "$frontmatter"; then
    err "${skill_name}: frontmatter 'name:' must match directory name '${skill_name}'"
  fi

  description="$(awk -F': ' '/^description: /{ sub(/^description: /, ""); print; exit }' <<< "$frontmatter")"
  if [[ -z "$description" ]]; then
    err "${skill_name}: frontmatter missing 'description:' field"
  else
    # Heuristic: description should not start with "I", "You", or "This skill"
    # (third-person rule from CONVENTIONS.md).
    case "$description" in
      "I "*|"You "*|"This skill "*|"This plugin "*)
        warn "${skill_name}: description should be third-person; starts with first/second person"
        ;;
    esac
    # Length guard — too short usually means no trigger keywords.
    desc_len=${#description}
    if (( desc_len < 80 )); then
      warn "${skill_name}: description is short (${desc_len} chars); add trigger keywords for better activation"
    fi
  fi

  # ---- 1, 2, 3, 4. Rule ID checks ----
  # All scans go through strip_fences so example snippets inside ```…```
  # blocks (which legitimately contain rule-shaped placeholders) don't
  # get treated as real index entries or rule headers.

  # Strip-fenced SKILL.md content for index, orphan, missing, and suffix checks.
  skill_stripped="$(strip_fences "$skill_file")"

  # Collect rule IDs from SKILL.md rule index (bullet form: "- **PREFIX-NNN** — ...").
  index_ids="$(grep -oE '^- \*\*[A-Z]{2,7}-[0-9]{3,}\*\*' <<< "$skill_stripped" \
    | sed -E 's/^- \*\*([A-Z]{2,7}-[0-9]{3,})\*\*$/\1/' | sort -u || true)"

  # Collect rule IDs from references/*.md (heading form: "## PREFIX-NNN — ...").
  ref_ids=""
  if [[ -d "${skill_dir}references" ]]; then
    for ref in "${skill_dir}references/"*.md; do
      [[ -f "$ref" ]] || continue
      strip_fences "$ref"
    done > "$refs_tmp" 2>/dev/null || true
    ref_ids="$(grep -oE '^## [A-Z]{2,7}-[0-9]{3,}' "$refs_tmp" 2>/dev/null | sed 's/^## //' | sort -u || true)"
  fi

  # Format check: anything claiming to be a rule but not matching the format.
  bad_format=""
  if [[ -s "$refs_tmp" ]]; then
    bad_format="$(grep -oE '^## [A-Z][A-Z0-9-]*' "$refs_tmp" \
      | sed 's/^## //' \
      | grep -vE '^[A-Z]{2,7}-[0-9]{3,}$' \
      | grep -E '^[A-Z]+-' \
      || true)"
  fi
  if [[ -n "$bad_format" ]]; then
    while IFS= read -r bad; do
      err "${skill_name}: rule header '${bad}' does not match format ^[A-Z]{2,7}-[0-9]{3,}$"
    done <<< "$bad_format"
  fi

  # Duplicate check: same rule ID appears twice in references.
  dup=""
  if [[ -s "$refs_tmp" ]]; then
    dup="$(grep -oE '^## [A-Z]{2,7}-[0-9]{3,}' "$refs_tmp" \
      | sed 's/^## //' \
      | sort | uniq -d || true)"
  fi
  if [[ -n "$dup" ]]; then
    while IFS= read -r d_id; do
      err "${skill_name}: duplicate rule entry: ${d_id}"
    done <<< "$dup"
  fi

  # Orphaned entry: ## header in references that's not an index bullet in SKILL.md.
  if [[ -n "$ref_ids" ]]; then
    while IFS= read -r rid; do
      if [[ -n "$rid" ]] && ! grep -qE "^- \*\*${rid}\*\*([[:space:]]|$)" <<< "$skill_stripped"; then
        err "${skill_name}: rule entry ${rid} exists in references but not in SKILL.md index"
      fi
    done <<< "$ref_ids"
  fi

  # Missing entry: index entry without a corresponding reference header (or missing references/ dir).
  if [[ -n "$index_ids" ]]; then
    if [[ ! -d "${skill_dir}references" ]]; then
      err "${skill_name}: SKILL.md lists rule index entries but references/ directory is missing"
    else
      while IFS= read -r iid; do
        if [[ -n "$iid" ]] && ! grep -qE "^## ${iid}( |$)" "$refs_tmp"; then
          err "${skill_name}: SKILL.md lists ${iid} but no ## ${iid} header in references/"
        fi
      done <<< "$index_ids"
    fi
  fi

  # ---- 7, 8. Requires. syntax and index agreement ----
  # Reference side: the first non-blank line under a rule heading may be
  # "**Requires.** <terms>"; a Requires line anywhere else is misplaced.
  ref_requires=""
  if [[ -s "$refs_tmp" ]]; then
    ref_requires="$(awk '
      /^## [A-Z][A-Z]*-[0-9][0-9]*( |$)/ { id = $2; fresh = 1; next }
      /^[[:space:]]*$/ { next }
      /^\*\*Requires\.\*\*/ {
        v = $0; sub(/^\*\*Requires\.\*\*[[:space:]]*/, "", v)
        if (fresh && id != "") print id "\t" v; else print "MISPLACED\t" (id != "" ? id : "?")
        fresh = 0; next
      }
      { fresh = 0 }
    ' "$refs_tmp")"
  fi
  # Suffix ordering: _(when: ...)_ must precede _(requires ...)_ on index lines.
  bad_suffix_order="$(grep -E '^- \*\*[A-Z]{2,7}-[0-9]{3,}\*\*.*_\(requires .+\)_.*_\(when: [^)]+\)_' <<< "$skill_stripped" \
    | sed -E 's/^- \*\*([A-Z]{2,7}-[0-9]{3,})\*\*.*/\1/' || true)"
  if [[ -n "$bad_suffix_order" ]]; then
    while IFS= read -r bad_id; do
      [[ -z "$bad_id" ]] && continue
      err "${skill_name}: ${bad_id} index line puts _(requires ...)_ before _(when: ...)_ (put _(when: ...)_ first)"
    done <<< "$bad_suffix_order"
  fi
  # Index side: "- **ID** — summary _(requires <terms>)_" at end of line.
  idx_requires="$(grep -E '^- \*\*[A-Z]{2,7}-[0-9]{3,}\*\*.*_\(requires .*\)_[[:space:]]*$' <<< "$skill_stripped" \
    | sed -E 's/^- \*\*([A-Z]{2,7}-[0-9]{3,})\*\*.*_\(requires (.*)\)_[[:space:]]*$/\1\t\2/' || true)"
  req_term='[a-z][a-z0-9-]*>=[0-9]+(\.[0-9]+)*( \(preview(: [a-z0-9][a-z0-9._-]*)?\))?'
  req_re="^${req_term}((, | or )${req_term})*$"
  while IFS=$'\t' read -r rid val; do
    [[ -z "$rid" ]] && continue
    if [[ "$rid" == MISPLACED ]]; then
      err "${skill_name}: **Requires.** line in ${val} is not directly under its rule heading"
      continue
    fi
    if ! grep -qE "$req_re" <<< "$val"; then
      err "${skill_name}: ${rid} **Requires.** '${val}' does not match '<component>>=<version>[ (preview[: feature])][, | or ...]'"
    fi
    idx_val="$(awk -F'\t' -v id="$rid" '$1 == id { print $2; exit }' <<< "$idx_requires")"
    if [[ -z "$idx_val" ]]; then
      err "${skill_name}: ${rid} has **Requires.** ${val} but its SKILL.md index line lacks _(requires ${val})_"
    elif [[ "$idx_val" != "$val" ]]; then
      err "${skill_name}: ${rid} index says requires '${idx_val}' but the reference says '${val}'"
    fi
  done <<< "$ref_requires"
  while IFS=$'\t' read -r iid ival; do
    [[ -z "$iid" ]] && continue
    if ! awk -F'\t' -v id="$iid" '$1 == id { f = 1 } END { exit !f }' <<< "$ref_requires"; then
      err "${skill_name}: ${iid} index line has _(requires ${ival})_ but its reference entry has no **Requires.** line"
    fi
  done <<< "$idx_requires"

  # ---- 9. Applicability tags ----
  # Index side: "_(when: <tag>)_"; each tag must be a row of the skill's
  # "## Applicability" table ("| `tag` | ... |").
  idx_when="$(grep -E '^- \*\*[A-Z]{2,7}-[0-9]{3,}\*\*' <<< "$skill_stripped" \
    | grep -oE '_\(when: [^)]*\)_' | sed -E 's/^_\(when: (.*)\)_$/\1/' | sort -u || true)"
  if [[ -n "$idx_when" ]]; then
    vocab="$(awk '/^## / { in_s = ($0 == "## Applicability") } in_s && /^\| `[a-z][a-z0-9-]*` \|/' <<< "$skill_stripped" \
      | sed -E 's/^\| `([a-z0-9-]+)`.*/\1/')"
    while IFS= read -r tag; do
      if ! grep -qxF "$tag" <<< "$vocab"; then
        err "${skill_name}: _(when: ${tag})_ is not a tag in its ## Applicability table"
      fi
    done <<< "$idx_when"
  fi

  # ---- 10. Four-part rule body check ----
  # Every "## PREFIX-NNN" entry in references/*.md must contain bold-prefixed
  # **What.**, **Why.**, **How.**, and **When NOT to apply.** paragraphs.
  if [[ -d "${skill_dir}references" ]]; then
    for ref in "${skill_dir}references/"*.md; do
      [[ -f "$ref" ]] || continue
      missing_parts="$(strip_fences "$ref" | awk '
        function flush() {
          if (id == "") return
          miss = ""
          if (!w) miss = miss (miss ? ", " : "") "**What.**"
          if (!y) miss = miss (miss ? ", " : "") "**Why.**"
          if (!h) miss = miss (miss ? ", " : "") "**How.**"
          if (!n) miss = miss (miss ? ", " : "") "**When NOT to apply.**"
          if (miss != "") print id "\t" miss
        }
        /^## / {
          flush()
          if ($0 ~ /^## [A-Z][A-Z]*-[0-9][0-9]*( |$)/) {
            id = $2; w = y = h = n = 0
          } else {
            id = ""
          }
          next
        }
        /^### Retired rule IDs/ { flush(); id = ""; next }
        id != "" {
          if (/^\*\*What\.\*\*/) w = 1
          if (/^\*\*Why\.\*\*/) y = 1
          if (/^\*\*How\.\*\*/) h = 1
          if (/^\*\*When NOT to apply\.\*\*/) n = 1
        }
        END { flush() }
      ')"
      if [[ -n "$missing_parts" ]]; then
        while IFS=$'\t' read -r rid miss; do
          [[ -z "$rid" ]] && continue
          err "${skill_name}: ${rid} (${ref#"$PLUGIN_ROOT"/}) missing required section(s): ${miss}"
        done <<< "$missing_parts"
      fi
    done
  fi

  # Track for cross-skill rule ID and prefix collision warnings.
  if [[ -n "$ref_ids" ]]; then
    declare -A skill_prefixes_seen=()
    while IFS= read -r rid; do
      [[ -z "$rid" ]] && continue
      if [[ -n "${all_rule_ids_seen[$rid]:-}" ]]; then
        warn "rule ID ${rid} appears in both ${all_rule_ids_seen[$rid]} and ${skill_name} (cross-skill collision)"
      else
        all_rule_ids_seen[$rid]="$skill_name"
      fi
      pfx="${rid%%-*}"
      if [[ -z "${skill_prefixes_seen[$pfx]:-}" ]]; then
        skill_prefixes_seen[$pfx]=1
        if [[ -n "${all_prefixes_seen[$pfx]:-}" ]]; then
          warn "rule prefix ${pfx}- appears in both ${all_prefixes_seen[$pfx]} and ${skill_name} (cross-skill prefix collision)"
        else
          all_prefixes_seen[$pfx]="$skill_name"
        fi
      fi
    done <<< "$ref_ids"
    unset skill_prefixes_seen
  fi

  # ---- 5. Dead link check ----
  # Find markdown links [text](path) where path is relative (no scheme).
  # Strip fences first so example links inside code blocks (e.g. illustrative
  # paths in the meta skill) don't get linted.
  for f in "$skill_file" "${skill_dir}references/"*.md; do
    [[ -f "$f" ]] || continue
    fdir="$(dirname "$f")"
    links="$(strip_fences "$f" | sed -E 's/`[^`]*`//g' | grep -oE '\]\([^)]+\)' | sed 's/^](//;s/)$//' || true)"
    while IFS= read -r link; do
      [[ -z "$link" ]] && continue
      case "$link" in
        http://*|https://*|mailto:*|//*) continue ;;
      esac
      path="${link%%#*}"
      [[ -z "$path" ]] && continue
      if [[ "$path" = /* ]]; then
        resolved="$path"
      else
        resolved="${fdir}/${path}"
      fi
      if [[ ! -e "$resolved" ]]; then
        err "${skill_name}: dead link in ${f#"$PLUGIN_ROOT"/}: ${link}"
      fi
    done <<< "$links"
  done
done

echo
if (( errors > 0 )); then
  printf "%sFAILED:%s %d error(s), %d warning(s)\n" "$RED" "$RESET" "$errors" "$warnings"
  exit 1
fi
if (( warnings > 0 )); then
  printf "%sPASSED with warnings:%s %d warning(s)\n" "$YEL" "$RESET" "$warnings"
  exit 0
fi
printf "%sPASSED:%s no issues\n" "$GRN" "$RESET"
exit 0
