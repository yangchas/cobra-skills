#!/usr/bin/env bash
# Portable one-shot card runner: dispatch -> postcard -> card_callback
# Usage: runcard.sh C1001
# Exit codes: 0 DONE+GREEN | 3 preflight failed | 4 BLOCKED | 5 PARTIAL | 6 gate RED | 7 no/invalid report
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FW="${CARD_FW_DIR:-fw}"
ID="${1:?usage: runcard.sh <CARD_ID>}"

OUT="$("$SCRIPT_DIR/dispatch.sh" "$FW/cards/$ID.md" 2>&1)"
RC=$?
if [ "$RC" -ne 0 ]; then
  echo "RUNCARD FAILED rc=$RC"
  echo "$OUT" | tail -10
  exit "$RC"
fi

POST="$(python3 "$SCRIPT_DIR/postcard.py" "$ID" 2>&1 | tail -14)"
python3 "$SCRIPT_DIR/card_callback.py" "$ID"
CB=$?
echo "$OUT" | tail -2
echo "$POST"
exit "$CB"
