#!/usr/bin/env python3
"""Portable preflight validator for multi-executor task cards (zero external dependencies)."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

VALID_ROLES = {"builder", "runner", "scout", "auditor", "scribe"}
VALID_EXECUTORS = {"codex", "claude", "gemini", "subagent", "custom"}
REQUIRED_FIELDS = ("ID", "ROLE", "SCOPE_WRITE", "ORACLE", "NOT_DO", "REPORT")


def parse_headers(text: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z_]+)\s*:\s*(.*)$", line)
        if m and m.group(1) not in headers:
            headers[m.group(1)] = m.group(2).strip()
    return headers


def validate_card(card_path: Path) -> list[str]:
    if not card_path.is_file():
        return [f"card file not found: {card_path}"]
    headers = parse_headers(card_path.read_text(encoding="utf-8", errors="replace"))
    errors: list[str] = []
    for field in REQUIRED_FIELDS:
        if not headers.get(field):
            errors.append(f"missing or empty required field: {field}")
    role = headers.get("ROLE", "").lower()
    if role and role not in VALID_ROLES:
        errors.append(f"invalid ROLE '{role}', expected one of {sorted(VALID_ROLES)}")
    executor = headers.get("EXECUTOR", "").lower()
    if executor and executor not in VALID_EXECUTORS:
        errors.append(f"invalid EXECUTOR '{executor}', expected one of {sorted(VALID_EXECUTORS)}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate task card metadata before dispatch")
    parser.add_argument("card", help="Path to card markdown file")
    args = parser.parse_args()
    path = Path(args.card)
    errors = validate_card(path)
    if errors:
        for err in errors:
            print(f"PREFLIGHT FAIL: {err}", file=sys.stderr)
        raise SystemExit(2)
    print(f"PREFLIGHT OK: {path}")


if __name__ == "__main__":
    main()
