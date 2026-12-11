#!/usr/bin/env bash
# Portable multi-executor card dispatcher (supports codex, claude, gemini, custom).
# Usage: dispatch.sh cards/C1001.md
# Env:
#   CARD_FW_DIR     Base fw directory (default: ./fw)
#   CARD_REPO_DIR   Target git repo/worktree (default: .)
#   CARD_EXECUTOR   Default executor if card header EXECUTOR: is unset (default: codex)
#   CARD_CUSTOM_CMD Command used when EXECUTOR=custom (reads prompt from stdin, writes report to stdout)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FW="${CARD_FW_DIR:-fw}"
REPO="${CARD_REPO_DIR:-.}"
CARD="${1:?usage: dispatch.sh <card.md>}"

get_hdr() {
  grep -m1 "^$1:" "$CARD" | cut -d: -f2- | xargs || true
}

python3 "$SCRIPT_DIR/preflight_check.py" "$CARD" || {
  echo "dispatch aborted: preflight failed" >&2
  exit 3
}

ID="$(get_hdr ID)"
ROLE="$(get_hdr ROLE)"
ROLE="${ROLE,,}"
MODEL_O="$(get_hdr MODEL)"
EFF_O="$(get_hdr EFFORT)"
EXEC="$(get_hdr EXECUTOR)"
EXEC="${EXEC:-${CARD_EXECUTOR:-codex}}"
EXEC="${EXEC%% *}"
EXEC="${EXEC,,}"

OUT="$FW/reports/$ID.md"
LOG="$FW/runs/$ID.log"
PROMPT="$FW/runs/$ID.prompt"
mkdir -p "$FW/reports" "$FW/runs/archive" "$FW/evidence/$ID"

# Archive previous attempt before overwriting
for f in "$OUT" "$LOG" "$PROMPT"; do
  if [ -s "$f" ]; then
    cp -p "$f" "$FW/runs/archive/$(basename "$f").$(date +%Y%m%d%H%M%S)"
  fi
done

# Pre-run working tree hash snapshot (for scope verification in postcard)
if git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git -c core.quotepath=off -C "$REPO" status --porcelain -uall | sed 's/^...//' | while read -r f; do
    if [ -f "$REPO/$f" ]; then
      echo "$(sha256sum "$REPO/$f" | cut -c1-16) $f"
    fi
  done | sort > "$FW/runs/$ID.before" || true
else
  : > "$FW/runs/$ID.before"
fi

ROLES_DIR="${CARD_ROLES_DIR:-$FW/roles}"
if [ ! -d "$ROLES_DIR" ]; then
  ROLES_DIR="$(cd "$SCRIPT_DIR/.." && pwd)/templates/roles"
fi

{
  [ -f "$ROLES_DIR/COMMON.md" ] && { echo "# COMMON"; cat "$ROLES_DIR/COMMON.md"; echo; }
  [ -f "$ROLES_DIR/$ROLE.md" ] && { echo "# ROLE ($ROLE)"; cat "$ROLES_DIR/$ROLE.md"; echo; }
  echo "# CARD"
  cat "$CARD"
  echo
  echo "# REPORT FORMAT (<=40 lines)"
  echo "VERDICT: DONE|BLOCKED|PARTIAL"
  echo "FACTS: (with evidence)"
  echo "CHANGES: (file: one-line summary)"
  echo "EVIDENCE: (command + key output lines)"
  echo "OPEN: (blockers or decisions needed)"
} > "$PROMPT"

: > "$LOG"
echo "executor=$EXEC role=$ROLE repo=$REPO" >> "$LOG"

case "$EXEC" in
  claude)
    M="${MODEL_O:-${CLAUDE_MODEL:-claude-sonnet-4-5}}"
    E="${EFF_O:-${CLAUDE_EFFORT:-medium}}"
    (cd "$REPO" && claude -p --model "$M" --effort "$E" --permission-mode bypassPermissions --output-format text < "$PROMPT" > "$OUT" 2>> "$LOG") || echo "claude exit $?" >> "$LOG"
    ;;
  codex)
    M="${MODEL_O:-${CODEX_MODEL:-gpt-5.3-codex}}"
    E="${EFF_O:-${CODEX_EFFORT:-medium}}"
    SB="read-only"
    [ "$ROLE" = "builder" ] || [ "$ROLE" = "runner" ] || [ "$ROLE" = "scribe" ] && SB="workspace-write"
    codex exec --ignore-user-config -m "$M" -c "model_reasoning_effort=$E" -s "$SB" -C "$REPO" -o "$OUT" - < "$PROMPT" >> "$LOG" 2>&1 || echo "codex exit $?" >> "$LOG"
    ;;
  gemini)
    M="${MODEL_O:-${GEMINI_MODEL:-gemini-2.5-pro}}"
    (cd "$REPO" && gemini -m "$M" -p "$(cat "$PROMPT")" > "$OUT" 2>> "$LOG") || echo "gemini exit $?" >> "$LOG"
    ;;
  custom)
    : "${CARD_CUSTOM_CMD:?CARD_CUSTOM_CMD must be set when EXECUTOR=custom}"
    (cd "$REPO" && eval "$CARD_CUSTOM_CMD" < "$PROMPT" > "$OUT" 2>> "$LOG") || echo "custom exit $?" >> "$LOG"
    ;;
  *)
    echo "unsupported EXECUTOR '$EXEC' (use codex|claude|gemini|custom or invoke subagent directly)" >&2
    exit 2
    ;;
esac

echo "report: $OUT ($(wc -l < "$OUT" 2>/dev/null || echo 0) lines) executor=$EXEC role=$ROLE"
