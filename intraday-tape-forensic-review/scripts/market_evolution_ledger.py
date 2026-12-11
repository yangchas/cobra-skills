#!/usr/bin/env python3
"""Incremental, PIT-clean multi-timepoint & cross-day A-share market evolution ledger.

Purpose:
  1. Permanently archive each trading day's multi-timepoint factor trajectory before TDengine's
     60-calendar-day retention rolls off raw `market_data1` ticks/auctions.
  2. Enforce universal `<5` prior-bar & `N/C` newly-listed IPO exclusion across all cross-sectional
     means (`clean_top50`, `clean_div45`, heavy-turnover buy/dump cohorts).
  3. Capture the full intraday clock:
       - 09:20 -> 09:24 -> 09:25 auction withdrawal / high-board last-60s surrender (`auction_snapshot_v2`)
       - 09:30:10 -> 09:31 -> 09:33 -> 09:35 -> 09:38 -> 09:45:00 -> 09:45:30 L1 microstructure slopes,
         limit-down pry-opens, heavy-turnover surge follow-through & dump bounce rates (`stock_tick_v2`)
       - 09:28 -> 09:35 -> 09:45 (PIT <=09:45:40) AND post-09:45 11:25 -> 13:30 -> 15:00 real-time
         Kaipan theme vs defensive bank capital migration (`Redis` / `cold_hot_plates_archive` / disk)
       - 15:00 EOD completion metrics (`eod_distress_score`, `eod_was_bull_trap`, `y_intraday_45_c`)
         kept strictly None/NaN on unclosed live sessions (live Redis `q2:*` goes to `live_diag_*` only).
  4. Derive cross-day causal evolution memory (`prev1_distress`, `distress_worsening_streak`,
     `prev1_was_bull_trap`, `prev2d_had_bull_trap`) strictly from `< trade_date` rows with zero lookahead.

Usage:
  # Incremental sync (skips already-complete EOD dates in ledger; refreshes unclosed/new dates in <3s):
  python market_evolution_ledger.py --sync --recent 8

  # Read-only single-day dry-run smoke test (zero file writes):
  python market_evolution_ledger.py --days 2026-12-08 --dry-run

  # Export full ledger + CSV to custom output paths (for research cards):
  python market_evolution_ledger.py --sync \
    --ledger /path/to/market_evolution_ledger.jsonl \
    --csv /path/to/market_evolution_41d.csv
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import os
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("TD_CONFIG", os.environ.get("TD_CONFIG", "/home/exedev/validation/operator-runs/taos-cfg"))
_engine_src = os.environ.get("ENGINE_CORE_SRC", "/home/exedev/repos/engine_core/src")
if _engine_src not in sys.path and Path(_engine_src).exists():
    sys.path.insert(0, _engine_src)

import numpy as np
import redis
from engine_core.data_pipeline.td_sink import connect_td
from engine_core.sentiment_review.adapters.td_reader import TDReader
from engine_core.strategy_engine import adapters

SCHEMA_VERSION = 1
TD_CFG = os.environ["TD_CONFIG"]
DEFAULT_LEDGER = Path(__file__).resolve().parent.parent / "data" / "market_evolution_ledger.jsonl"
TICK_CUTS = [
    "09:30:10",
    "09:31:00",
    "09:32:00",
    "09:33:00",
    "09:35:00",
    "09:38:00",
    "09:45:00",
    "09:45:30",
]
HP_EXCLUDED_CODES = set(
    "801351 801366 801522 801574 801740 801751 801306 801573 801572 "
    "801310 801743 801450 801033 801631 801530 801862 801856 801314 801082".split()
)
HP_NOISE_WORDS = (
    "ST", "增长", "预增", "亏损", "次新", "国有", "专精", "科创", "破净",
    "中字头", "昨日", "百元", "融资", "融券", "深股通", "沪股通", "MSCI",
    "标普", "富时", "转债", "基金", "机构", "同花顺",
)
DEFENSIVE_WORDS = ("银行", "高股息", "股息", "煤炭", "电力", "高速", "水务")


def avg(xs):
    vals = [float(x) for x in xs if x is not None and math.isfinite(float(x))]
    return float(np.mean(vals)) if vals else None


def med(xs):
    vals = [float(x) for x in xs if x is not None and math.isfinite(float(x))]
    return float(np.median(vals)) if vals else None


def rnd(val, ndigits=4):
    if val is None or (isinstance(val, float) and not math.isfinite(val)):
        return None
    return round(float(val), ndigits)


def pct_tick(row):
    if not row:
        return None
    px = row.get("px_milli") or 0
    pc = row.get("pc_milli") or 0
    return (px / pc - 1.0) * 100.0 if (px > 0 and pc > 0) else None


def lim_ratio(sym, st_flag=False):
    if st_flag:
        return 0.05
    if sym.startswith(("30", "68")):
        return 0.20
    if sym.startswith(("8", "4", "92")):
        return 0.30
    return 0.10


def _redis_client():
    url = os.environ.get("REDIS_URL", "")
    candidates = []
    if url.startswith("redis://"):
        try:
            host_port = url.split("redis://", 1)[1].split("/", 1)[0]
            h, p = host_port.split(":")
            candidates.append((h, int(p)))
        except Exception:
            pass
    candidates.extend([("127.0.0.1", 6380), ("127.0.0.1", 6379)])
    for host, port in candidates:
        try:
            cli = redis.Redis(host=host, port=port, db=0, decode_responses=True, socket_timeout=1.5)
            cli.ping()
            return cli
        except Exception:
            continue
    return None


def load_redis_q2(day: str):
    cli = _redis_client()
    if not cli:
        return {}
    try:
        syms = sorted(cli.smembers(f"q2:active:{day.replace('-', '')}"))
        if not syms:
            return {}
        pipe = cli.pipeline()
        for s in syms:
            pipe.hgetall(f"q2:{s}")
        out = {}
        for s, d in zip(syms, pipe.execute()):
            if not d:
                continue
            px = int(d.get("px") or 0) / 1000.0
            pc = int(d.get("pc") or 0) / 1000.0
            if px > 0 and pc > 0:
                out[str(s).zfill(6)] = {
                    "cl": px,
                    "pc": pc,
                    "pct": (px / pc - 1.0) * 100.0,
                    "amt": float(d.get("amt") or 0),
                }
        return out
    except Exception:
        return {}


def extract_hot_plate_timeline(conn, day: str):
    """Extract PIT morning (<=09:45:40) and post-09:45 sector capital flows across 3 storage tiers."""
    frames = []

    def add_rows(src_key, rows):
        if isinstance(rows, list) and len(rows) >= 150:
            rf0 = rows[0].get("raw_fields") if isinstance(rows[0], dict) else None
            if rf0 and len(rf0) >= 13:
                avail = str(rows[0].get("available_at") or "")
                smax = str(rows[0].get("source_max", rows[0].get("response_max", "")))
                if avail[:10] == day:
                    frames.append((avail[11:19], avail, smax, str(src_key), rows))

    # Tier 1: TD cold_hot_plates_archive
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                f"SELECT version, available_at, chunk_no, chunk_count, payload "
                f"FROM core_data.cold_hot_plates_archive WHERE trade_date = '{day}' AND chunk_no >= 0"
            )
            chunks = defaultdict(list)
            for ver, avail, cno, ccnt, pl in cur.fetchall():
                chunks[(str(ver), str(avail))].append((int(cno), int(ccnt), bytes(pl)))
            for (ver, _), parts in chunks.items():
                parts.sort()
                if parts and len(parts) == parts[0][1] and [p[0] for p in parts] == list(range(len(parts))):
                    obj = json.loads(b"".join(p[2] for p in parts))
                    add_rows(f"td:{ver}", obj.get("rows", []))
        finally:
            cur.close()
    except Exception:
        pass

    # Tier 2: Redis live supplement (important for current day intraday)
    cli = _redis_client()
    if cli:
        try:
            for k in cli.scan_iter(match=f"core:cache:data:hot_plates:{day}:*", count=500):
                try:
                    obj = json.loads(cli.get(k))
                    add_rows(f"redis:{k}", obj.get("rows") if isinstance(obj, dict) else obj)
                except Exception:
                    continue
        except Exception:
            pass

    # Tier 3: Disk fallback ($CORE_DATA_ROOT/hot_plates/trade_date=YYYY-MM-DD)
    if not frames:
        disk_dir = Path(os.environ.get("CORE_DATA_ROOT", "/home/exedev/core-data")) / "hot_plates" / f"trade_date={day}"
        if disk_dir.exists():
            for p in sorted(disk_dir.glob("**/rows.jsonl.gz")):
                try:
                    with gzip.open(p, "rt", encoding="utf-8") as fh:
                        add_rows(f"disk:{p.parent.name}", [json.loads(line) for line in fh if line.strip()])
                except Exception:
                    continue

    slots = {
        "28": ("09:25:00", "09:29:00", False),
        "35": ("09:33:00", "09:36:00", False),
        "45": ("09:40:00", "09:45:40", False),
        "1125": ("11:15:00", "11:35:00", False),
        "1330": ("13:20:00", "13:45:00", False),
        "1500": ("14:55:00", "15:35:00", True),
    }
    res = {}
    for slot, (lo, hi, allow_1500) in slots.items():
        cands = []
        for tm, avail, smax, skey, rows in frames:
            if allow_1500 and (smax == "1500" or lo <= tm <= hi):
                cands.append((avail, skey, rows))
            elif not allow_1500 and smax != "1500" and lo <= tm <= hi:
                cands.append((avail, skey, rows))
        prefix = f"hp_{slot}" if slot in ("28", "35", "45") else f"post45_hp_{slot}"
        if not cands:
            res[f"{prefix}_top5_net_yi"] = None
            res[f"{prefix}_netpos_pct"] = None
            res[f"{prefix}_def_net_yi"] = None
            continue
        _, _, chosen = max(cands, key=lambda x: (x[0], x[1]))
        active_nets = []
        def_nets = []
        seen = set()
        for r in chosen:
            rf = r.get("raw_fields") or ()
            if len(rf) < 13:
                continue
            code, name = str(rf[0]), str(rf[1])
            if code in seen or code in HP_EXCLUDED_CODES or name.endswith(("省", "市", "区", "板块")):
                continue
            seen.add(code)
            net_yi = float(rf[6] or 0.0) / 1e8
            if any(dw in name for dw in DEFENSIVE_WORDS):
                def_nets.append(net_yi)
            if any(nw in name for nw in HP_NOISE_WORDS):
                continue
            active_nets.append(net_yi)
        active_nets.sort(reverse=True)
        res[f"{prefix}_top5_net_yi"] = rnd(sum(active_nets[:5]), 3) if active_nets else None
        res[f"{prefix}_netpos_pct"] = (
            rnd(sum(1 for x in active_nets if x > 0) / len(active_nets) * 100.0, 2) if active_nets else None
        )
        res[f"{prefix}_def_net_yi"] = rnd(sum(def_nets), 3) if def_nets else None

    if res.get("hp_45_top5_net_yi") is not None and res.get("hp_28_top5_net_yi") is not None:
        res["hp_dnet_28_to_45_yi"] = rnd(res["hp_45_top5_net_yi"] - res["hp_28_top5_net_yi"], 3)
    else:
        res["hp_dnet_28_to_45_yi"] = None
    return res


class DailyContextCache:
    """Preloads daily_kline_v1 & limit_up_detail_v1 once across the query span for fast O(1) lookups."""

    def __init__(self, conn, min_target_day: str, max_target_day: str):
        self.conn = conn
        start_q = (date.fromisoformat(min_target_day) - timedelta(days=110)).isoformat()
        cur = conn.cursor()
        cur.execute(
            f"SELECT ts, symbol, open, high, low, close, pre_close, amount_yuan "
            f"FROM core_data.daily_kline_v1 WHERE ts >= '{start_q} 00:00:00' "
            f"AND ts <= '{max_target_day} 23:59:59' ORDER BY ts"
        )
        self.k_by_day = defaultdict(dict)
        self.sym_dates = defaultdict(list)
        kdates_set = set()
        for ts, s, op, hi, lo, cl, pc, amt in cur.fetchall():
            if cl is None or pc is None or cl <= 0 or pc <= 0:
                continue
            d = str(ts)[:10]
            sym = str(s).zfill(6)
            kdates_set.add(d)
            self.k_by_day[d][sym] = {
                "o": float(op or 0.0),
                "h": float(hi or 0.0),
                "l": float(lo or 0.0),
                "c": float(cl),
                "pc": float(pc),
                "amt": float(amt or 0.0),
                "pct": (float(cl) / float(pc) - 1.0) * 100.0,
            }
            self.sym_dates[sym].append(d)
        self.kdates = sorted(kdates_set)

        self.th_map = defaultdict(dict)
        cur.execute(
            f"SELECT ts, symbol, theme FROM core_data.limit_up_detail_v1 "
            f"WHERE ts >= '{start_q} 00:00:00' AND ts <= '{max_target_day} 23:59:59'"
        )
        for ts, s, th in cur.fetchall():
            self.th_map[str(ts)[:10]][str(s).zfill(6)] = str(th or "")
        cur.close()

        # Precompute TRUE consecutive limit-up streak, broken-board & limit-down flags
        reader_ctx = TDReader(config=TD_CFG)
        names_ctx, _ = adapters._live_names(reader_ctx, f"{max_target_day}T08:55:00+08:00")
        self.lu_flag = defaultdict(set)
        self.brk_flag = defaultdict(set)
        self.ld_flag = defaultdict(set)
        self.streak = defaultdict(dict)
        for i, d in enumerate(self.kdates):
            prev_d = self.kdates[i - 1] if i > 0 else None
            for s, v in self.k_by_day[d].items():
                if s.startswith(("8", "4", "92")) or "ST" in str(names_ctx.get(s, "")).upper():
                    continue
                rl = lim_ratio(s, False)
                lu_px = round(v["pc"] * (1.0 + rl), 2)
                ld_px = round(v["pc"] * (1.0 - rl), 2)
                if v["c"] >= lu_px - 0.011:
                    self.lu_flag[d].add(s)
                    self.streak[d][s] = (self.streak[prev_d].get(s, 0) + 1) if prev_d else 1
                else:
                    if v["h"] >= lu_px - 0.011:
                        self.brk_flag[d].add(s)
                    if v["c"] <= ld_px + 0.011:
                        self.ld_flag[d].add(s)

    def prior_trading_day(self, day: str):
        prior = [d for d in self.kdates if d < day]
        return prior[-1] if prior else None

    def prior_bars_90d(self, day: str, sym: str) -> int:
        lo = (date.fromisoformat(day) - timedelta(days=90)).isoformat()
        return sum(1 for d in self.sym_dates.get(sym, ()) if lo <= d < day)


def compute_single_day(
    day: str,
    conn,
    reader: TDReader,
    ctx: DailyContextCache,
    quote_mem: dict | None = None,
) -> dict:
    prev_d = ctx.prior_trading_day(day)
    names, name_src = adapters._live_names(reader, f"{day}T08:55:00+08:00")
    lo_90d = (date.fromisoformat(day) - timedelta(days=90)).isoformat()

    seasoned_memo: dict[str, bool] = {}

    def is_seasoned(sym: str) -> bool:
        hit = seasoned_memo.get(sym)
        if hit is not None:
            return hit
        if sym.startswith(("8", "4", "92")):
            seasoned_memo[sym] = False
            return False
        nm = str(names.get(sym, "")).strip().upper()
        if "ST" in nm or "退" in nm or nm.startswith(("N", "C")):
            seasoned_memo[sym] = False
            return False
        cnt = sum(1 for d0 in ctx.sym_dates.get(sym, ()) if lo_90d <= d0 < day)
        ok = cnt >= 5
        seasoned_memo[sym] = ok
        return ok

    # 1. Auction 3-slice (09:20, 09:24, 09:25)
    cur = conn.cursor()
    cur.execute(
        f"SELECT auction_tag, symbol, px_milli, chg_bp, match_amt_yuan, rest_bid_amt_yuan, rest_ask_amt_yuan "
        f"FROM market_data1.auction_snapshot_v2 WHERE ts >= '{day} 09:00:00' AND ts <= '{day} 09:26:00'"
    )
    auc_raw = defaultdict(dict)
    for tag, sym, px, chg, mamt, rbid, rask in cur.fetchall():
        s = str(sym).zfill(6)
        px_v = float(px or 0.0) / 1000.0
        auc_raw[str(tag)][s] = {
            "px": px_v,
            "ret": float(chg) / 100.0 if (chg is not None and px_v > 0) else None,
            "mamt": float(mamt or 0.0),
            "rbid": float(rbid or 0.0),
            "rask": float(rask or 0.0),
        }
    cur.close()
    t_keys = sorted(auc_raw.keys())
    a20 = auc_raw.get(next((k for k in t_keys if "20" in k), ""), {})
    a24 = auc_raw.get(next((k for k in t_keys if "24" in k), ""), {})
    a25 = auc_raw.get(next((k for k in t_keys if "25" in k), ""), {})

    def auc_stats(ad):
        rets = [v["ret"] for s, v in ad.items() if is_seasoned(s) and v["ret"] is not None]
        if not rets:
            return None, None
        return rnd(sum(1 for r in rets if r > 0.001) / len(rets) * 100.0, 2), rnd(med(rets), 3)

    up20, med20 = auc_stats(a20)
    up24, med24 = auc_stats(a24)
    up25, med25 = auc_stats(a25)

    seal24_yi = rnd(
        sum(
            v["rbid"]
            for s, v in a24.items()
            if is_seasoned(s) and v["ret"] is not None and v["ret"] >= lim_ratio(s) * 98.5 and v["rbid"] > 0
        )
        / 1e8,
        3,
    ) if a24 else None
    nuke24_yi = rnd(
        sum(
            v["rask"]
            for s, v in a24.items()
            if is_seasoned(s) and v["ret"] is not None and v["ret"] <= -lim_ratio(s) * 98.5 and v["rask"] > 0
        )
        / 1e8,
        3,
    ) if a24 else None
    match25_yi = rnd(
        sum(v["mamt"] for s, v in a25.items() if is_seasoned(s) and v["px"] > 0) / 1e8, 3
    ) if a25 else None

    ylu_set = {s for s in ctx.lu_flag.get(prev_d, set()) if is_seasoned(s)} if prev_d else set()
    y2bp_set = {s for s, lb in ctx.streak.get(prev_d, {}).items() if lb >= 2 and is_seasoned(s)} if prev_d else set()
    y3bp_set = {s for s, lb in ctx.streak.get(prev_d, {}).items() if lb >= 3 and is_seasoned(s)} if prev_d else set()
    ybrk_set = {s for s in ctx.brk_flag.get(prev_d, set()) if is_seasoned(s)} if prev_d else set()
    yld_set = {s for s in ctx.ld_flag.get(prev_d, set()) if is_seasoned(s)} if prev_d else set()

    ylu_ret20 = rnd(avg([a20[s]["ret"] for s in ylu_set if s in a20]), 3)
    ylu_ret24 = rnd(avg([a24[s]["ret"] for s in ylu_set if s in a24]), 3)
    ylu_ret25 = rnd(avg([a25[s]["ret"] for s in ylu_set if s in a25]), 3)

    ylu_deltas = [
        a25[s]["ret"] - a20[s]["ret"]
        for s in ylu_set
        if s in a20 and s in a25 and a20[s]["ret"] is not None and a25[s]["ret"] is not None
    ]
    ylu_withdraw_rate = (
        rnd(sum(1 for dlt in ylu_deltas if dlt <= -3.0) / len(ylu_deltas) * 100.0, 2) if ylu_deltas else None
    )
    ylu_rush_cnt = sum(1 for dlt in ylu_deltas if dlt >= 2.0) if ylu_deltas else None

    hi3b_last60s_drop_cnt = sum(
        1
        for s in y3bp_set
        if s in a24 and s in a25 and a24[s]["ret"] is not None and a25[s]["ret"] is not None
        and (a25[s]["ret"] - a24[s]["ret"]) <= -5.0
    )

    # 2. Opening 15-minute L1 tick snapshots (09:30:10 .. 09:45:30)
    snaps = {c: adapters._ticks(reader, day, c) for c in TICK_CUTS}
    s30, s31, s32, s33, s35, s38, s4500, s4530 = [snaps[c] for c in TICK_CUTS]
    if quote_mem is not None:
        quote_mem[(day, "4500")] = {
            s: float(r.get("px_milli") or 0.0) for s, r in s4500.items() if float(r.get("px_milli") or 0.0) > 0
        }
        quote_mem[(day, "4530_seas")] = {
            s: float(r.get("px_milli") or 0.0)
            for s, r in s4530.items()
            if is_seasoned(s) and float(r.get("px_milli") or 0.0) > 0
        }

    # Raw vs Clean-IPO div45 at 09:45:00 (aligned with production adapters._compute_egc45_inputs)
    raw_pool_4500 = [
        (float(r.get("amt_yuan") or 0.0), pct_tick(r), s)
        for s, r in s4500.items()
        if not s.startswith(("8", "4", "92"))
        and "ST" not in str(names.get(s, "")).upper()
        and "退" not in str(names.get(s, ""))
        and pct_tick(r) is not None
    ]
    raw_pool_4500.sort(key=lambda x: (-x[0], x[2]))
    raw_div45 = (
        rnd(avg([x[1] for x in raw_pool_4500[:50]]) - med([x[1] for x in raw_pool_4500]), 4)
        if raw_pool_4500 else None
    )

    excluded_ipos = [
        f"{s}|{names.get(s, '')}|{ctx.prior_bars_90d(day, s)}|{ret:+.1f}%"
        for _, ret, s in raw_pool_4500[:50]
        if not is_seasoned(s)
    ]

    clean_pool_4500 = [x for x in raw_pool_4500 if is_seasoned(x[2])]
    clean_top50_syms_4500 = {x[2] for x in clean_pool_4500[:50]}
    clean_div45 = (
        rnd(avg([x[1] for x in clean_pool_4500[:50]]) - med([x[1] for x in clean_pool_4500]), 4)
        if clean_pool_4500 else None
    )

    def snap_metrics(sd):
        rets, t50_rets = [], []
        lu_c = ld_c = 0
        tot_amt = 0.0
        for s, r in sd.items():
            if not is_seasoned(s):
                continue
            p = pct_tick(r)
            if p is None:
                continue
            rets.append(p)
            tot_amt += float(r.get("amt_yuan") or 0.0)
            if s in clean_top50_syms_4500:
                t50_rets.append(p)
            lm = lim_ratio(s, False) * 98.5
            if p >= lm and float(r.get("av1") or 0.0) == 0.0:
                lu_c += 1
            if p <= -lm and float(r.get("bv1") or 0.0) == 0.0:
                ld_c += 1
        if not rets:
            return None, None, None, None, 0, 0, 0.0
        up_v = sum(1 for p in rets if p > 0.001) / len(rets) * 100.0
        med_v = med(rets)
        t50_v = avg(t50_rets)
        div_v = (t50_v - med_v) if (t50_v is not None and med_v is not None) else None
        return rnd(up_v, 2), rnd(med_v, 3), rnd(t50_v, 3), rnd(div_v, 4), lu_c, ld_c, tot_amt / 1e8

    _, _, _, _, _, _, amt30_yi = snap_metrics(s30)
    up31, med31, _, _, _, _, _ = snap_metrics(s31)
    _, _, _, _, _, _, amt32_yi = snap_metrics(s32)
    up33, _, _, _, _, _, amt33_yi = snap_metrics(s33)
    up35, med35, top50_35, div35, lu35, ld35, amt35_yi = snap_metrics(s35)
    up38, med38, top50_38, _, lu38, ld38, _ = snap_metrics(s38)
    up45, med45, top50_45, div4530, lu45, ld45, _ = snap_metrics(s4530)

    amt_3032_pm = max(0.0, amt32_yi - amt30_yi) / 2.0
    amt_3335_pm = max(0.0, amt35_yi - amt33_yi) / 2.0
    vol_slope = rnd(amt_3335_pm / amt_3032_pm, 4) if amt_3032_pm > 0 else None

    m_ups = [x for x in (up31, up33, up35) if x is not None]
    peak_up_31_35 = max(m_ups) if m_ups else None
    fade_35peak_to_45 = rnd(up45 - peak_up_31_35, 2) if (up45 is not None and peak_up_31_35 is not None) else None

    t_ups = [x for x in (up31, up33, up35, up38) if x is not None]
    trough_up_31_38 = min(t_ups) if t_ups else None
    rebound_trough_to_45 = (
        rnd(up45 - trough_up_31_38, 2) if (up45 is not None and trough_up_31_38 is not None) else None
    )

    peak_ld_35_38 = max(ld35, ld38)
    pry_open_ld_to_45 = peak_ld_35_38 - ld45

    # Heavy-turnover surge follow-through & dump bounce (ex-IPO)
    surge, dumps = [], []
    for s, r45 in s4530.items():
        if not is_seasoned(s) or s not in s30 or s not in s35:
            continue
        p30, p35, p45 = pct_tick(s30[s]), pct_tick(s35[s]), pct_tick(r45)
        if None in (p30, p35, p45):
            continue
        da1 = max(0.0, float(s35[s].get("amt_yuan") or 0.0) - float(s30[s].get("amt_yuan") or 0.0)) / 1e8
        if (p35 - p30) > 1.5 and da1 >= 0.5:
            surge.append((da1 * (p35 - p30), p45 - p35))
        if (p35 - p30) < -1.5 and da1 >= 0.5:
            dumps.append((da1 * (p30 - p35), p45 - p35))
    surge.sort(reverse=True)
    dumps.sort(reverse=True)
    s_top = surge[:10]
    d_top = dumps[:10]
    buy_cont_rate = rnd(sum(1 for x in s_top if x[1] >= 0.0) / len(s_top), 3) if s_top else None
    buy_cont_avg = rnd(avg([x[1] for x in s_top]), 3) if s_top else None
    dump_bounce_rate = rnd(sum(1 for x in d_top if x[1] > 0.0) / len(d_top), 3) if d_top else None
    dump_bounce_avg = rnd(avg([x[1] for x in d_top]), 3) if d_top else None

    # 3. Four Old-Cycle Cohorts (20 -> 25 -> 35 -> 45)
    def cohort_rets(cset):
        if not cset:
            return None, None, None, None
        r20 = rnd(avg([a20[s]["ret"] for s in cset if s in a20]), 3)
        r25 = rnd(avg([a25[s]["ret"] for s in cset if s in a25]), 3)
        r35 = rnd(avg([pct_tick(s35.get(s)) for s in cset]), 3)
        r45 = rnd(avg([pct_tick(s4530.get(s)) for s in cset]), 3)
        return r20, r25, r35, r45

    y2bp_20, y2bp_25, y2bp_35, y2bp_45 = cohort_rets(y2bp_set)
    ybrk_top5 = set(
        s for _, s in sorted(
            [(ctx.k_by_day.get(prev_d, {}).get(s, {}).get("amt", 0.0), s) for s in ybrk_set], reverse=True
        )[:5]
    )
    _, ybrk_top5_25, ybrk_top5_35, ybrk_top5_45 = cohort_rets(ybrk_top5)

    th_groups = defaultdict(list)
    if prev_d:
        for s in ylu_set:
            th = ctx.th_map.get(prev_d, {}).get(s, "")
            key_th = th.split("+")[0].split("(")[0].strip() if th else ""
            if key_th:
                th_groups[key_th].append(s)
    yhot_top3_syms = {
        s for _, slist in sorted(th_groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:3] for s in slist
    }
    _, yhot_top3_25, yhot_top3_35, yhot_top3_45 = cohort_rets(yhot_top3_syms)
    _, yld_25, yld_35, yld_45 = cohort_rets(yld_set)

    max_streak_prev = max(ctx.streak.get(prev_d, {}).values(), default=0) if prev_d else 0

    # 4. Kaipan real-time sector capital migration (09:28 -> 09:35 -> 09:45 -> 11:25 -> 13:30 -> 15:00)
    hp_flow = extract_hot_plate_timeline(conn, day)

    # 5. EOD outcomes (strictly None if day is not yet closed in daily_kline_v1!)
    kd_today = ctx.k_by_day.get(day, {})
    is_complete_eod = len(kd_today) >= 4000
    close_up = close_med = close_lu = close_brk = close_ld = None
    eod_drop = eod_rebound = eod_distress = eod_bull_trap = y_intraday_45_c = None
    eod_open_to_close_mkt = None
    live_diag_up = live_diag_med = live_diag_ret_from_45 = None

    if is_complete_eod:
        c_pcts, intraday_45_c_list, oc_list = [], [], []
        for s, kv in kd_today.items():
            if not is_seasoned(s):
                continue
            c_pcts.append(kv["pct"])
            if kv["o"] > 0:
                oc_list.append((kv["c"] / kv["o"] - 1.0) * 100.0)
            r45 = s4530.get(s)
            px45 = (r45.get("px_milli") or 0) / 1000.0 if r45 else 0.0
            if px45 > 0:
                intraday_45_c_list.append((kv["c"] / px45 - 1.0) * 100.0)
        close_up = rnd(sum(1 for p in c_pcts if p > 0.001) / len(c_pcts) * 100.0, 2) if c_pcts else None
        close_med = rnd(med(c_pcts), 3)
        close_lu = len([s for s in ctx.lu_flag.get(day, set()) if is_seasoned(s)])
        close_brk = len([s for s in ctx.brk_flag.get(day, set()) if is_seasoned(s)])
        close_ld = len([s for s in ctx.ld_flag.get(day, set()) if is_seasoned(s)])
        y_intraday_45_c = rnd(avg(intraday_45_c_list), 4)
        eod_open_to_close_mkt = rnd(avg(oc_list), 4)

        all_m_ups = [x for x in (up31, up33, up35, up45) if x is not None]
        all_t_ups = [x for x in (up31, up33, up35, up38, up45) if x is not None]
        if all_m_ups and close_up is not None:
            eod_drop = rnd(max(all_m_ups) - close_up, 2)
        if all_t_ups and close_up is not None:
            eod_rebound = rnd(close_up - min(all_t_ups), 2)

        w_term = (ylu_withdraw_rate / 100.0) if ylu_withdraw_rate is not None else None
        d_term = (max(0.0, eod_drop) / 40.0) if eod_drop is not None else None
        p_term = ((close_ld + close_brk) / 80.0) if (close_ld is not None and close_brk is not None) else None
        eod_distress = rnd(avg([w_term, d_term, p_term]), 4)
        eod_bull_trap = int(
            bool(
                all_m_ups
                and max(all_m_ups) >= 50.0
                and (
                    (eod_drop is not None and eod_drop >= 18.0)
                    or (
                        y_intraday_45_c is not None
                        and y_intraday_45_c <= -1.0
                        and ((close_ld or 0) + (close_brk or 0)) >= 40
                    )
                )
            )
        )
    else:
        q2 = load_redis_q2(day)
        if q2:
            q_pcts, q_from45 = [], []
            for s, qv in q2.items():
                if not is_seasoned(s):
                    continue
                q_pcts.append(qv["pct"])
                r45 = s4530.get(s)
                px45 = (r45.get("px_milli") or 0) / 1000.0 if r45 else 0.0
                if px45 > 0:
                    q_from45.append((qv["cl"] / px45 - 1.0) * 100.0)
            live_diag_up = rnd(sum(1 for p in q_pcts if p > 0.001) / len(q_pcts) * 100.0, 2) if q_pcts else None
            live_diag_med = rnd(med(q_pcts), 3)
            live_diag_ret_from_45 = rnd(avg(q_from45), 4)

    # Store per-symbol 09:45:00 / 09:45:30 summary helper via deterministic overnight calculation pass
    rec = {
        "schema_version": SCHEMA_VERSION,
        "trade_date": day,
        "prev_date": prev_d,
        "is_complete_eod": is_complete_eod,
        "name_source": name_src,
        "seasoned_cnt": len(clean_pool_4500),
        "excluded_top50_ipos": ";".join(excluded_ipos),
        # Auction 09:20 -> 09:24 -> 09:25
        "up20": up20,
        "up24": up24,
        "up25": up25,
        "med20": med20,
        "med24": med24,
        "med25": med25,
        "seal24_yi": seal24_yi,
        "nuke24_yi": nuke24_yi,
        "match25_yi": match25_yi,
        "ylu_cnt": len(ylu_set),
        "ylu_ret20": ylu_ret20,
        "ylu_ret24": ylu_ret24,
        "ylu_ret25": ylu_ret25,
        "ylu_withdraw_rate": ylu_withdraw_rate,
        "ylu_rush_cnt": ylu_rush_cnt,
        "hi3b_last60s_drop_cnt": hi3b_last60s_drop_cnt,
        # Opening 15-min 09:30 -> 09:45
        "up31": up31,
        "up33": up33,
        "up35": up35,
        "up38": up38,
        "up45": up45,
        "med31": med31,
        "med35": med35,
        "med38": med38,
        "med45": med45,
        "peak_up_31_35": peak_up_31_35,
        "fade_35peak_to_45": fade_35peak_to_45,
        "trough_up_31_38": trough_up_31_38,
        "rebound_trough_to_45": rebound_trough_to_45,
        "clean_top50_35": top50_35,
        "clean_top50_38": top50_38,
        "clean_top50_45": top50_45,
        "clean_div35": div35,
        "raw_div45": raw_div45,
        "clean_div45": clean_div45,
        "clean_div4530": div4530,
        "lu35": lu35,
        "lu38": lu38,
        "lu45": lu45,
        "ld35": ld35,
        "ld38": ld38,
        "ld45": ld45,
        "peak_ld_35_38": peak_ld_35_38,
        "pry_open_ld_to_45": pry_open_ld_to_45,
        "vol_slope_3335_vs_3032": vol_slope,
        "buy_cand_cnt": len(surge),
        "clean_buy_cont_rate": buy_cont_rate,
        "clean_buy_cont_avg": buy_cont_avg,
        "dump_cand_cnt": len(dumps),
        "clean_dump_bounce_rate": dump_bounce_rate,
        "clean_dump_bounce_avg": dump_bounce_avg,
        # Old-cycle cohorts
        "max_streak_prev": max_streak_prev,
        "y2bp_cnt": len(y2bp_set),
        "ybrk_cnt": len(ybrk_set),
        "yld_cnt": len(yld_set),
        "pain_prev1": len(ybrk_set) + len(yld_set),
        "y2bp_20": y2bp_20,
        "y2bp_25": y2bp_25,
        "y2bp_35": y2bp_35,
        "y2bp_45": y2bp_45,
        "d_y2bp_20_45": rnd(y2bp_45 - y2bp_20, 3) if (y2bp_45 is not None and y2bp_20 is not None) else None,
        "ybrk_top5_25": ybrk_top5_25,
        "ybrk_top5_35": ybrk_top5_35,
        "ybrk_top5_45": ybrk_top5_45,
        "yhot_top3_25": yhot_top3_25,
        "yhot_top3_35": yhot_top3_35,
        "yhot_top3_45": yhot_top3_45,
        "yld_25": yld_25,
        "yld_35": yld_35,
        "yld_45": yld_45,
        # Kaipan real-time sector capital flow (morning PIT <=09:45:40 + post-09:45 trajectory)
        **hp_flow,
        # EOD realized state (strictly None if unclosed)
        "close_up": close_up,
        "close_med": close_med,
        "close_lu": close_lu,
        "close_brk": close_brk,
        "close_ld": close_ld,
        "eod_morning_to_close_drop": eod_drop,
        "eod_trough_to_close_rebound": eod_rebound,
        "eod_distress_score": eod_distress,
        "eod_was_bull_trap": eod_bull_trap,
        "eod_open_to_close_mkt": eod_open_to_close_mkt,
        "y_intraday_45_c": y_intraday_45_c,
        # Live intraday diagnostic (populated ONLY when is_complete_eod is False)
        "live_diag_up": live_diag_up,
        "live_diag_med": live_diag_med,
        "live_diag_ret_from_45": live_diag_ret_from_45,
    }
    return rec


def compute_overnight_45_to_next45(
    day_t: str,
    day_t1: str,
    reader: TDReader,
    ctx: DailyContextCache,
    quote_mem: dict | None = None,
):
    """Exact seasoned equal-weight return from day_t 09:45:30 px to day_t1 09:45:00 px."""
    q0 = quote_mem.get((day_t, "4530_seas")) if quote_mem else None
    q1 = quote_mem.get((day_t1, "4500")) if quote_mem else None
    if q0 is None:
        names_t, _ = adapters._live_names(reader, f"{day_t}T08:55:00+08:00")
        s_t = adapters._ticks(reader, day_t, "09:45:30")
        q0 = {}
        for sym, r0 in s_t.items():
            if sym.startswith(("8", "4", "92")):
                continue
            nm = str(names_t.get(sym, "")).strip().upper()
            if "ST" in nm or "退" in nm or nm.startswith(("N", "C")):
                continue
            if ctx.prior_bars_90d(day_t, sym) >= 5 and float(r0.get("px_milli") or 0.0) > 0:
                q0[sym] = float(r0["px_milli"])
    if q1 is None:
        s_t1 = adapters._ticks(reader, day_t1, "09:45:00")
        q1 = {sym: float(r1["px_milli"]) for sym, r1 in s_t1.items() if float(r1.get("px_milli") or 0.0) > 0}
    if not q0 or not q1:
        return None
    rets = [(q1[sym] / p0 - 1.0) * 100.0 for sym, p0 in q0.items() if sym in q1 and p0 > 0 and q1[sym] > 0]
    return rnd(avg(rets), 4) if rets else None


def attach_cross_day_and_targets(
    records: list[dict],
    reader: TDReader | None,
    ctx: DailyContextCache | None,
    quote_mem: dict | None = None,
):
    """Attach strictly causal lag features (< trade_date) and forward evaluation targets."""
    records.sort(key=lambda r: r["trade_date"])
    worsening_run = 0
    for i, r in enumerate(records):
        p1 = records[i - 1] if i >= 1 else None
        p2 = records[i - 2] if i >= 2 else None
        n1 = records[i + 1] if (i + 1) < len(records) else None

        r["prev1_wdr"] = p1.get("ylu_withdraw_rate") if p1 else None
        r["wdr_2d_mean"] = (
            rnd(avg([p1.get("ylu_withdraw_rate"), p2.get("ylu_withdraw_rate")]), 2)
            if (p1 and p2) else r["prev1_wdr"]
        )
        r["prev1_aft_ret"] = p1.get("y_intraday_45_c") if p1 else None
        r["aft_bleed_2d_sum"] = (
            rnd((p1.get("y_intraday_45_c") or 0.0) + (p2.get("y_intraday_45_c") or 0.0), 4)
            if (p1 and p2 and p1.get("y_intraday_45_c") is not None and p2.get("y_intraday_45_c") is not None)
            else None
        )
        r["prev1_distress"] = p1.get("eod_distress_score") if p1 else None
        r["prev2_distress"] = p2.get("eod_distress_score") if p2 else None
        r["distress_delta_1d"] = (
            rnd(r["prev1_distress"] - r["prev2_distress"], 4)
            if (r["prev1_distress"] is not None and r["prev2_distress"] is not None)
            else None
        )
        if p1 and p1.get("eod_distress_score") is not None:
            d1 = p1["eod_distress_score"]
            d2 = p2.get("eod_distress_score") if p2 else None
            if d1 >= 0.52 or (d2 is not None and d1 > d2 + 0.03 and d1 >= 0.42):
                worsening_run += 1
            else:
                worsening_run = 0
            r["distress_worsening_streak"] = worsening_run
        else:
            r["distress_worsening_streak"] = None

        r["prev1_was_bull_trap"] = p1.get("eod_was_bull_trap") if p1 else None
        if p1 and p1.get("eod_was_bull_trap") is not None:
            bt2 = p2.get("eod_was_bull_trap") if p2 else 0
            r["prev2d_had_bull_trap"] = int(bool(p1["eod_was_bull_trap"] or bt2))
        else:
            r["prev2d_had_bull_trap"] = None

        # Forward targets (strictly for research evaluation, never used as day-T inputs)
        if n1:
            r["y_fwd1d_mkt"] = n1.get("eod_open_to_close_mkt") if n1.get("is_complete_eod") else None
            if r.get("y_ov_45_to_next45") is None and reader is not None and ctx is not None:
                r["y_ov_45_to_next45"] = compute_overnight_45_to_next45(
                    r["trade_date"], n1["trade_date"], reader, ctx, quote_mem
                )
        else:
            r["y_fwd1d_mkt"] = None
            r["y_ov_45_to_next45"] = None
    return records


def print_evolution_table(records: list[dict], recent_n: int):
    subset = records[-recent_n:] if recent_n > 0 else records
    print(
        f"\n{'=' * 132}\n"
        f"【COBRA 多时点跨日情绪演化记忆矩阵】 共 {len(records)} 日归档 | 展示最近 {len(subset)} 日 (已剔除 <5 日无涨跌幅新股)\n"
        f"{'=' * 132}"
    )
    hdr = (
        f"{'日期':10s} | {'前恶化(连)/骗':12s} | {'撤单% /3B弃':10s} | "
        f"{'早盘Up 35→38→45(走V/退)':23s} | {'净Div45':7s} | {'LD撬/砸反抽':11s} | "
        f"{'旧2B+/热45':11s} | {'板块净流28→45→终':17s} | {'午后/完结定性':16s}"
    )
    print(hdr)
    print("-" * 132)
    for r in subset:
        pd_s = f"{r['prev1_distress']:.2f}" if r.get("prev1_distress") is not None else " N/A"
        ws_s = str(r.get("distress_worsening_streak") if r.get("distress_worsening_streak") is not None else "-")
        bt_s = "骗" if r.get("prev1_was_bull_trap") == 1 else ("近骗" if r.get("prev2d_had_bull_trap") == 1 else " -")
        col_prev = f"{pd_s}({ws_s}d)/{bt_s:2s}"

        wdr = f"{r['ylu_withdraw_rate']:4.1f}%" if r.get("ylu_withdraw_rate") is not None else " N/A "
        drp = r.get("hi3b_last60s_drop_cnt") or 0
        col_auc = f"{wdr}/{drp:d}只"

        u35 = f"{r['up35']:4.1f}" if r.get("up35") is not None else " N/A"
        u38 = f"{r['up38']:4.1f}" if r.get("up38") is not None else " N/A"
        u45 = f"{r['up45']:4.1f}" if r.get("up45") is not None else " N/A"
        reb = r.get("rebound_trough_to_45") or 0.0
        fad = r.get("fade_35peak_to_45") or 0.0
        slope_tag = f"V+{reb:.0f}" if reb >= 10 else (f"退{fad:.0f}" if fad <= -8 else f"{u45}")
        col_up = f"{u35}→{u38}→{u45}({slope_tag:>5s})"

        div_s = f"{r['clean_div45']:+6.2f}" if r.get("clean_div45") is not None else "  N/A "
        pry = r.get("pry_open_ld_to_45") or 0
        dbr = f"{r['clean_dump_bounce_rate']*100:3.0f}%" if r.get("clean_dump_bounce_rate") is not None else "N/A"
        col_abs = f"{pry:+2d}家/{dbr:>4s}"

        y2 = f"{r['y2bp_45']:+4.1f}" if r.get("y2bp_45") is not None else " N/A"
        yh = f"{r['yhot_top3_45']:+4.1f}" if r.get("yhot_top3_45") is not None else " N/A"
        col_old = f"{y2}/{yh}"

        n28 = f"{r['hp_28_top5_net_yi']:+4.1f}" if r.get("hp_28_top5_net_yi") is not None else " N/A"
        n45 = f"{r['hp_45_top5_net_yi']:+4.1f}" if r.get("hp_45_top5_net_yi") is not None else " N/A"
        n15 = f"{r['post45_hp_1500_top5_net_yi']:+5.1f}" if r.get("post45_hp_1500_top5_net_yi") is not None else (
            f"午{r['post45_hp_1125_top5_net_yi']:+4.1f}" if r.get("post45_hp_1125_top5_net_yi") is not None else "  N/A"
        )
        col_hp = f"{n28}→{n45}→{n15}"

        if r.get("is_complete_eod"):
            aft = f"{r['y_intraday_45_c']:+5.2f}%" if r.get("y_intraday_45_c") is not None else "  N/A "
            etag = "骗炮闷杀" if r.get("eod_was_bull_trap") == 1 else (
                "恶化扩散" if (r.get("eod_distress_score") or 0) >= 0.55 else "正常完结"
            )
            col_eod = f"{aft} [{etag}]"
        else:
            lret = f"{r['live_diag_ret_from_45']:+5.2f}%" if r.get("live_diag_ret_from_45") is not None else "盘中"
            lup = f"Up{r['live_diag_up']:.0f}%" if r.get("live_diag_up") is not None else ""
            col_eod = f"盘中{lret} {lup}"

        print(
            f"{r['trade_date']:10s} | {col_prev:12s} | {col_auc:10s} | {col_up:23s} | "
            f"{div_s:7s} | {col_abs:11s} | {col_old:11s} | {col_hp:17s} | {col_eod}"
        )


def load_ledger(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    out = {}
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("schema_version") == SCHEMA_VERSION and obj.get("trade_date"):
                out[obj["trade_date"]] = obj
    return out


def save_ledger(path: Path, records: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(path)


def export_csv(path: Path, records: list[dict]):
    if not records:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = list(records[0].keys())
    for r in records[1:]:
        for k in r.keys():
            if k not in cols:
                cols.append(k)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols)
        writer.writeheader()
        for r in records:
            writer.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})


def discover_td_auction_dates(conn) -> list[str]:
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT trade_date FROM market_data1.auction_snapshot_v2 ORDER BY trade_date")
    days = []
    for (v,) in cur.fetchall():
        if not v:
            continue
        s = str(v)[:10]
        norm = s if "-" in s else f"{s[:4]}-{s[4:6]}-{s[6:8]}"
        if len(norm) == 10 and norm >= "2026-10-01":
            days.append(norm)
    cur.close()
    return sorted(set(days))


def main():
    ap = argparse.ArgumentParser(description="Cobra incremental multi-timepoint market evolution ledger")
    ap.add_argument("--sync", action="store_true", help="Incrementally sync all new/unclosed TD dates into ledger")
    ap.add_argument("--days", help="Comma-separated YYYY-MM-DD dates to compute/refresh")
    ap.add_argument("--force", action="store_true", help="Recompute even if date is already complete in ledger")
    ap.add_argument("--dry-run", action="store_true", help="Compute and print without writing ledger/CSV")
    ap.add_argument("--recent", type=int, default=7, help="Number of recent days to print (0 = print all)")
    ap.add_argument("--ledger", default=str(DEFAULT_LEDGER), help="Path to persistent JSONL ledger")
    ap.add_argument("--csv", default="", help="Optional CSV export path")
    args = ap.parse_args()

    ledger_path = Path(args.ledger)
    existing = load_ledger(ledger_path)

    conn = connect_td()
    reader = TDReader(config=TD_CFG)
    avail_td_days = discover_td_auction_dates(conn)

    if args.days:
        req_days = [x.strip() for x in args.days.split(",") if x.strip()]
    elif args.sync:
        req_days = [
            d for d in avail_td_days
            if args.force or d not in existing or not existing[d].get("is_complete_eod")
        ]
    else:
        req_days = []

    ctx = None
    quote_mem: dict = {}
    if req_days:
        all_dates_span = sorted(set(existing.keys()) | set(req_days) | set(avail_td_days[-2:]))
        ctx = DailyContextCache(conn, min(all_dates_span), max(all_dates_span))
        for d in req_days:
            existing[d] = compute_single_day(d, conn, reader, ctx, quote_mem)

    records = attach_cross_day_and_targets(list(existing.values()), reader if req_days else None, ctx, quote_mem)
    conn.close()

    if not args.dry_run and (args.sync or args.days):
        save_ledger(ledger_path, records)
    if not args.dry_run and args.csv:
        export_csv(Path(args.csv), records)

    print_evolution_table(records, args.recent)


if __name__ == "__main__":
    main()
