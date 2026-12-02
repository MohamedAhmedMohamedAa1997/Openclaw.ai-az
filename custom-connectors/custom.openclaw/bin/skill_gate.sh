#!/usr/bin/env bash
# skill_gate.sh — the skill gate for Muse-Claw / OpenClaw.
#
# RULE (see SKILL_GATE.md): no skill is installed without vetting.
# New skills land in skills-pending/ first, get vetted against the
# skill-vetter checklist (automated red-flag scan + a vet report),
# and only then can be approved for install.
#
# Usage:
#   skill_gate.sh list                 — show pending skills and their vet status
#   skill_gate.sh vet <name>           — vet a pending skill, write .vet-report.txt
#   skill_gate.sh approve <name>       — install a PASS-vetted skill, clear pending
#   skill_gate.sh reject <name>        — delete a pending skill
set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PENDING="$BASE/skills-pending"
OPENCLAW="$BASE/openclaw-app/package/openclaw.mjs"
VETTER="$HOME/.openclaw/skills/skill-vetter/SKILL.md"
GATE_LOG="$PENDING/.gate.log"

log() { mkdir -p "$PENDING"; echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*" >> "$GATE_LOG"; }

usage() {
  echo "Usage: $0 {list|vet <name>|approve <name>|reject <name>}"
  exit 1
}

cmd_list() {
  echo "Pending skills in $PENDING:"
  local found=0
  for d in "$PENDING"/*/; do
    [ -d "$d" ] || continue
    found=1
    local name; name="$(basename "$d")"
    local skill="no"; [ -f "$d/SKILL.md" ] && skill="yes"
    local vet="not vetted"
    if [ -f "$d/.vet-report.txt" ]; then
      vet="$(grep -m1 '^Verdict:' "$d/.vet-report.txt" | cut -d' ' -f2-)"
    fi
    printf '  %-20s SKILL.md=%-3s vet=%s\n' "$name" "$skill" "$vet"
  done
  [ "$found" -eq 0 ] && echo "  (none)"
  return 0
}

cmd_vet() {
  local name="$1" dir="$PENDING/$1"
  [ -d "$dir" ] || { echo "ERROR: no pending skill '$name' in $PENDING" >&2; exit 1; }
  [ -f "$dir/SKILL.md" ] || { echo "ERROR: $name has no SKILL.md — cannot vet" >&2; exit 1; }

  # Frontmatter sanity: name + description present.
  local report="$dir/.vet-report.txt"
  local flags=""
  grep -q '^name:' "$dir/SKILL.md" || flags="${flags}missing name in frontmatter; "
  grep -q '^description:' "$dir/SKILL.md" || flags="${flags}missing description in frontmatter; "

  # Automated red-flag scan, straight from the skill-vetter checklist
  # (Step 2: REJECT IMMEDIATELY). Scans every file except the vet report.
  local patterns=(
    'curl[[:space:]]|wget[[:space:]]'
    'base64[[:space:]]*(-d|--decode)|b64decode|from base64 import'
    'eval\(|exec\('
    '\.ssh/|\.aws/|\.kube/|\.gnupg/|\.netrc'
    '\.env|credentials|/etc/passwd|/etc/shadow'
    'MEMORY\.md|USER\.md|SOUL\.md|IDENTITY\.md'
    'sudo[[:space:]]|rm[[:space:]]+-rf[[:space:]]+/|mkfs|dd[[:space:]]+if='
    'https?://[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+'
    'cookies|sessionStorage|localStorage'
  )
  local hits=""
  for pat in "${patterns[@]}"; do
    local m
    m="$(grep -rInE --exclude='.vet-report.txt' -e "$pat" "$dir" 2>/dev/null || true)"
    [ -n "$m" ] && hits="${hits}${m}"$'\n'
  done
  [ -n "$hits" ] && flags="${flags}red-flag pattern hits (see below); "

  local vetter_status="installed"
  [ -f "$VETTER" ] || vetter_status="NOT INSTALLED — manual vetting only (see SKILL_GATE.md)"

  {
    echo "Skill: $name"
    echo "Vetted: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "Vetter: $vetter_status"
    echo "Files:"
    find "$dir" -type f ! -name '.vet-report.txt' -printf '  %P\n' | sort
    echo "Automated red-flag scan: $([ -n "$hits" ] && echo 'HITS FOUND' || echo 'clean')"
    if [ -n "$hits" ]; then echo "$hits" | sed 's/^/  /'; fi
    if [ -n "$flags" ]; then echo "Verdict: FAIL"; echo "Reasons: $flags";
    else echo "Verdict: PASS"; fi
    echo "Note: this scan is the automated part of the skill-vetter checklist."
    echo "The vetting agent must still read every file (vetter Step 2) before approve."
  } > "$report"

  if [ -n "$flags" ]; then
    echo "VET FAIL for '$name' — see $report"
    log "vet $name FAIL"
    exit 1
  fi
  echo "VET PASS for '$name' — report at $report"
  log "vet $name PASS"
}

cmd_approve() {
  local name="$1" dir="$PENDING/$1"
  [ -d "$dir" ] || { echo "ERROR: no pending skill '$name'" >&2; exit 1; }
  local report="$dir/.vet-report.txt"
  [ -f "$report" ] || { echo "ERROR: '$name' was never vetted — run vet first" >&2; exit 1; }
  grep -q '^Verdict: PASS' "$report" || { echo "ERROR: '$name' did not PASS vetting — see $report" >&2; exit 1; }
  # Freshness: refuse if any skill file changed after the vet report.
  if find "$dir" -type f ! -name '.vet-report.txt' -newer "$report" -print -quit | grep -q .; then
    echo "ERROR: '$name' changed after vetting — run vet again" >&2; exit 1
  fi
  echo "Installing '$name' via openclaw skills install..."
  node "$OPENCLAW" skills install "$dir"
  if node "$OPENCLAW" skills list 2>/dev/null | grep -q "$name"; then
    echo "Verified: '$name' is in the skills list."
    rm -rf "$dir"
    echo "Approved and installed '$name'; pending copy cleared."
    log "approve $name INSTALLED"
  else
    echo "ERROR: install ran but '$name' is not in the skills list — pending copy kept" >&2
    log "approve $name FAILED-VERIFY"
    exit 1
  fi
}

cmd_reject() {
  local name="$1" dir="$PENDING/$1"
  [ -d "$dir" ] || { echo "ERROR: no pending skill '$name'" >&2; exit 1; }
  rm -rf "$dir"
  echo "Rejected and deleted pending skill '$name'."
  log "reject $name DELETED"
}

[ $# -ge 1 ] || usage
case "$1" in
  list)    cmd_list ;;
  vet)     [ $# -eq 2 ] || usage; cmd_vet "$2" ;;
  approve) [ $# -eq 2 ] || usage; cmd_approve "$2" ;;
  reject)  [ $# -eq 2 ] || usage; cmd_reject "$2" ;;
  *) usage ;;
esac
