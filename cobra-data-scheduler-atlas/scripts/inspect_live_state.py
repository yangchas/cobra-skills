#!/usr/bin/env python3
"""Read-only live state inspector for Cobra data assets, scheduler, services, and repos.

Run with:
  /home/exedev/services/engine-next/shared/venv/bin/python \
    /home/exedev/repos/.agents/skills/cobra-data-scheduler-atlas/scripts/inspect_live_state.py
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

CORE_DATA = Path(os.environ.get("CORE_DATA_ROOT", "/home/exedev/core-data"))
TAOS_CFG = "/home/exedev/validation/operator-runs/taos-cfg"


def _cmd(args: list[str]) -> str:
    try:
        out = subprocess.check_output(args, stderr=subprocess.STDOUT, text=True, timeout=5)
        return out.strip()
    except Exception as exc:
        return f"ERR: {exc}"


def inspect_strategies() -> None:
    print("=== 1. STRATEGIES MATRIX ===")
    path = CORE_DATA / "shadow_strategies" / "strategies.json"
    if not path.is_file():
        print("  missing:", path)
        return
    cfg = json.loads(path.read_text(encoding="utf-8"))
    enabled = [k for k, v in cfg.items() if isinstance(v, dict) and v.get("enabled") is True]
    disabled = [k for k, v in cfg.items() if isinstance(v, dict) and v.get("enabled") is False]
    print(f"  enabled ({len(enabled)}): {enabled}")
    print(f"  retired/disabled ({len(disabled)}): {disabled}")


def inspect_services_and_scheduler() -> None:
    print("\n=== 2. SERVICES & GUARDIAND ===")
    tickd_active = _cmd(["systemctl", "is-active", "tickd"])
    tickd_target = str(Path("/home/exedev/services/tickd/current").resolve()) if Path("/home/exedev/services/tickd/current").exists() else "missing"
    print(f"  tickd.service: {tickd_active} -> {tickd_target}")
    hb_path = CORE_DATA / "guardian-native" / "state" / "heartbeat.json"
    if hb_path.is_file():
        hb = json.loads(hb_path.read_text(encoding="utf-8"))
        print(f"  guardiand heartbeat: config_version={hb.get('config_version')} hash={str(hb.get('config_hash'))[:16]}... last_tick={hb.get('last_tick_at')} next_due={hb.get('next_due')}")
    cfg_path = CORE_DATA / "guardian-native" / "config.json"
    if cfg_path.is_file():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        print(f"  config.json version={cfg.get('config_version')} | key strategy & mail events:")
        watch = ("preopen_market_history_0845", "c6_preopen_signal", "auction_seal_facts_0926",
                 "auction_report_0926", "v1_open_signal_0932", "open_report_0935",
                 "open_report_0945", "shadow_strategy_0946", "shadow_strategy_eod_1525",
                 "close_recap", "night_recap")
        by_id = {ev.get("id"): ev for ev in cfg.get("events", [])}
        for eid in watch:
            ev = by_id.get(eid)
            if not ev:
                continue
            trig = (ev.get("trigger") or {}).get("start") or (ev.get("trigger") or {}).get("at") or ""
            deps = [d.get("id") for d in (ev.get("depends_on") or []) if isinstance(d, dict)]
            print(f"    {trig:8s} | {'ON ' if ev.get('enabled', True) else 'OFF'} | {eid:28s} | deps={deps or '-'}")


def inspect_repos() -> None:
    print("\n=== 3. REPOSITORIES ===")
    for repo in ("/home/exedev/repos/engine_core", "/home/exedev/repos/engine_core-live"):
        head = _cmd(["git", "-C", repo, "log", "-n", "1", "--oneline"])
        dirty = _cmd(["git", "-C", repo, "status", "--short"]).splitlines()
        print(f"  {repo}: {head} | dirty_files={len(dirty)}")
        for line in dirty[:5]:
            print(f"    {line}")


def inspect_tdengine() -> None:
    print("\n=== 4. TDENGINE O(1) SPANS & REFERENCE SNAPSHOTS ===")
    try:
        import taos
        conn = taos.connect(config=TAOS_CFG)
    except Exception as exc:
        print(f"  TDengine unavailable: {exc}")
        return
    try:
        cur = conn.cursor()
        tables = (
            ("core_data.daily_kline_v1", "ts"),
            ("core_data.daily_dde_v1", "ts"),
            ("core_data.limit_up_detail_v1", "trade_date"),
            ("market_data1.stock_tick_v2", "ts"),
            ("market_data1.auction_snapshot_v2", "ts"),
            ("stock_tick_history_2026.kaipanla_fenbi2", "ts"),
            ("stock_market_history_2026.dragon_tiger_daily_v2", "ts"),
            ("stock_market_history_2026.key_monitoring_period_v1", "ts"),
        )
        for tbl, col in tables:
            try:
                cur.execute(f"SELECT FIRST({col}), LAST({col}) FROM {tbl}")
                row = cur.fetchone()
                print(f"  {tbl:52s} | {str(row[0])[:10]} ~ {str(row[1])[:10]}")
            except Exception as exc:
                print(f"  {tbl:52s} | ERR: {exc}")
        print("  Latest ACTIVE ReferenceSnapshotStore markers:")
        for ds in ("plate_members", "stock_static", "plate_registry"):
            cur.execute(
                "SELECT version, row_count, source, available_at "
                f"FROM core_data.reference_snapshot_versions WHERE dataset='{ds}' "
                "AND snapshot_state='ACTIVE' ORDER BY ts DESC LIMIT 1"
            )
            row = cur.fetchone()
            print(f"    {ds:16s} -> {row}")
        cur.close()
    finally:
        conn.close()


def inspect_redis() -> None:
    print("\n=== 5. REDIS LIVE CACHES ===")
    try:
        import redis
        r = redis.Redis(host=os.environ.get("REDIS_HOST", "127.0.0.1"),
                        port=int(os.environ.get("REDIS_PORT", "6379")),
                        socket_connect_timeout=1.0, socket_timeout=1.5)
        r.ping()
    except Exception as exc:
        print(f"  Redis unavailable: {exc}")
        return
    for pattern in ("core:cache:data:plate_members:*", "core:auction:full:*:0925"):
        keys = sorted(r.keys(pattern))
        summary = [(k.decode(), r.ttl(k)) for k in keys[-4:]]
        print(f"  {pattern:34s} (total={len(keys)}): {summary}")


if __name__ == "__main__":
    inspect_strategies()
    inspect_services_and_scheduler()
    inspect_repos()
    inspect_tdengine()
    inspect_redis()
