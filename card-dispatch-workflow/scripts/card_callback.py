#!/usr/bin/env python3
"""Portable card completion callback: summarizes verdict + gate status into JSON & exit code.

Usage:
  python3 card_callback.py C1001 [--gate-pass]
  python3 card_callback.py --ack C1001

Environment:
  CARD_FW_DIR: base directory containing reports/, evidence/, callbacks/ (default: ./fw)

Exit codes:
  0: DONE + gate GREEN
  4: BLOCKED
  5: PARTIAL
  6: DONE + gate RED
  7: missing or invalid report
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path


def fw_root(override: str | None = None) -> Path:
    return Path(override or os.environ.get("CARD_FW_DIR", "fw"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Process finished card report and gate status")
    parser.add_argument("card_id", help="Card ID, e.g. C1001")
    parser.add_argument("--fw-dir", help="Override CARD_FW_DIR")
    parser.add_argument("--ack", action="store_true", help="Mark callback as acknowledged by orchestrator")
    parser.add_argument("--gate-pass", action="store_true", help="Treat gate as GREEN even without evidence AUTO.md")
    args = parser.parse_args()

    root = fw_root(args.fw_dir)
    cb_dir = root / "callbacks"
    cb_dir.mkdir(parents=True, exist_ok=True)
    cb_file = cb_dir / f"{args.card_id}.json"

    if args.ack:
        if not cb_file.is_file():
            raise SystemExit(f"callback file not found: {cb_file}")
        data = json.loads(cb_file.read_text(encoding="utf-8"))
        data["acked"] = True
        cb_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"CALLBACK ACKED {args.card_id}")
        raise SystemExit(0)

    rep = root / "reports" / f"{args.card_id}.md"
    auto = root / "evidence" / args.card_id / "AUTO.md"
    text = rep.read_text(encoding="utf-8", errors="replace") if rep.is_file() else ""
    m = re.search(r"^VERDICT:\s*\**\s*(DONE|BLOCKED|PARTIAL)", text, re.M | re.I)
    verdict = m.group(1).upper() if m else "NOREPORT"

    gate_green = args.gate_pass or (auto.is_file() and "AUTO-RESULT: GREEN" in auto.read_text(encoding="utf-8", errors="replace"))
    gate = "GREEN" if gate_green else "RED"

    why = ""
    for key in ("OPEN", "FACTS"):
        k = re.search(rf"^{key}:\s*(.+)", text, re.M)
        if k:
            why = k.group(1).strip()[:200]
            break

    code = {"DONE": 0 if gate == "GREEN" else 6, "BLOCKED": 4, "PARTIAL": 5}.get(verdict, 7)
    payload = {
        "id": args.card_id,
        "verdict": verdict,
        "gate": gate,
        "why": why,
        "ts": time.strftime("%F %T"),
        "acked": False,
    }
    cb_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"CALLBACK {args.card_id} {verdict} gate={gate} exit={code} :: {why}")
    raise SystemExit(code)


if __name__ == "__main__":
    main()
