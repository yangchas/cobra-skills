#!/usr/bin/env python3
"""Portable post-card mechanical check (replaces police + postcard):
Verifies builder commit prefix and checks changed files stay inside SCOPE_WRITE.
Writes evidence/<ID>/AUTO.md with AUTO-RESULT: GREEN | RED.
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import time
from pathlib import Path


def parse_headers(text: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z_]+)\s*:\s*(.*)$", line)
        if m and m.group(1) not in headers:
            headers[m.group(1)] = m.group(2).strip()
    return headers


def git_out(repo: Path, *args: str) -> str:
    res = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else ""


def in_scope(rel_path: str, repo: Path, scope_items: list[str]) -> bool:
    abs_path = str((repo / rel_path).resolve())
    for item in scope_items:
        norm = item.rstrip("/")
        if rel_path == norm or rel_path.startswith(norm + "/") or fnmatch.fnmatch(rel_path, item):
            return True
        if abs_path == norm or abs_path.startswith(norm + "/") or fnmatch.fnmatch(abs_path, item):
            return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Post-card mechanical scope & commit check")
    parser.add_argument("card_id", help="Card ID, e.g. C1001")
    parser.add_argument("--fw-dir", help="Override CARD_FW_DIR")
    parser.add_argument("--repo-dir", help="Override CARD_REPO_DIR")
    args = parser.parse_args()

    fw = Path(args.fw_dir or os.environ.get("CARD_FW_DIR", "fw"))
    repo = Path(args.repo_dir or os.environ.get("CARD_REPO_DIR", ".")).resolve()
    card_path = fw / "cards" / f"{args.card_id}.md"
    rep_path = fw / "reports" / f"{args.card_id}.md"
    out_dir = fw / "evidence" / args.card_id
    out_dir.mkdir(parents=True, exist_ok=True)
    auto_path = out_dir / "AUTO.md"

    lines = [f"# AUTO {args.card_id} {time.strftime('%F %T')}"]
    red_reasons: list[str] = []

    if not card_path.is_file():
        red_reasons.append(f"card missing: {card_path}")
        headers: dict[str, str] = {}
    else:
        headers = parse_headers(card_path.read_text(encoding="utf-8", errors="replace"))

    rep_text = rep_path.read_text(encoding="utf-8", errors="replace") if rep_path.is_file() else ""
    m = re.search(r"^VERDICT:\s*\**\s*(DONE|BLOCKED|PARTIAL)", rep_text, re.M | re.I)
    verdict = m.group(1).upper() if m else "NOREPORT"
    lines.append(f"verdict: {verdict}")
    if verdict not in {"DONE", "PARTIAL"}:
        red_reasons.append(f"verdict={verdict}")

    role = headers.get("ROLE", "").lower()
    commit_flag = headers.get("COMMIT", "no").lower()
    scope_items = [s.strip() for s in headers.get("SCOPE_WRITE", "").split(",") if s.strip()]

    if role == "builder" and commit_flag == "yes" and git_out(repo, "rev-parse", "--is-inside-work-tree") == "true":
        head_line = git_out(repo, "log", "-1", "--format=%h %s")
        lines.append(f"HEAD: {head_line}")
        if f"{args.card_id}:" not in head_line:
            red_reasons.append(f"HEAD commit subject does not contain '{args.card_id}:'")
        changed = [f for f in git_out(repo, "show", "--name-only", "--format=", "HEAD").splitlines() if f.strip()]
        for rel in changed:
            if scope_items and not in_scope(rel, repo, scope_items):
                red_reasons.append(f"out-of-scope commit file: {rel}")

    for r in red_reasons:
        lines.append(f"RED: {r}")

    result = "GREEN" if not red_reasons else "RED"
    lines.append(f"AUTO-RESULT: {result} -> {auto_path}")
    auto_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    raise SystemExit(0 if result == "GREEN" else 1)


if __name__ == "__main__":
    main()
