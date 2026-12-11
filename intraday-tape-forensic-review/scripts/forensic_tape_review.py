#!/usr/bin/env python3
"""Read-only multi-factor, multi-timepoint intraday forensic tape review tool.

Covers:
  1. 09:20 -> 09:24 -> 09:25 auction evolution (withdrawal rate, rush count, seal/nuke amounts, high-board last-60s tricks)
  2. 09:30 -> 09:31 -> 09:33 -> 09:35 -> 09:38 -> 09:40 -> 09:45 minute-by-minute breadth, style, Top50 divergence, turnover slope
  3. Opening heavy-turnover capital flow: 09:30->09:35 top buyers follow-through & top dumpers bounce rate + peak->09:45 top dumpers/buyers
  4. True consecutive limit-up ladder (computed from daily_kline_v1, immune to limit_up_detail_v1 empty-level truncation) + 4 cohorts feedback
  5. Post-close cross-check via daily_kline_v1 (or live Redis q2:* fallback) + daily_dde_v1 Top50 vs Rest capital flow + Redis hot_plates timeline
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict

os.environ.setdefault("TD_CONFIG", os.environ.get("TD_CONFIG", "/home/exedev/validation/operator-runs/taos-cfg"))
_engine_src = os.environ.get("ENGINE_CORE_SRC", "/home/exedev/repos/engine_core/src")
if _engine_src not in sys.path and os.path.exists(_engine_src):
    sys.path.insert(0, _engine_src)

import redis
from engine_core.data_pipeline.td_sink import connect_td
from engine_core.sentiment_review.adapters.td_reader import TDReader
from engine_core.strategy_engine import adapters

TD_CFG = os.environ["TD_CONFIG"]
CUTS = ["09:30:10", "09:31:00", "09:33:00", "09:35:00", "09:38:00", "09:40:00", "09:45:00", "09:45:30"]


def avg(arr):
    return sum(arr) / len(arr) if arr else 0.0


def pct_t(row):
    px, pc = row.get("px_milli", 0), row.get("pc_milli", 0)
    return (px - pc) / pc * 100.0 if (px > 0 and pc > 0) else None


def is_st(names, sym):
    return "ST" in names.get(sym, "").upper()


def lim_ratio(sym, st_flag=False):
    if st_flag:
        return 0.05
    if sym.startswith(("30", "68")):
        return 0.20
    if sym.startswith(("8", "4", "92")):
        return 0.30
    return 0.10


def load_redis_q2(day):
    try:
        r = redis.Redis(host="127.0.0.1", port=6379, db=0, decode_responses=True, socket_timeout=2)
        syms = sorted(r.smembers(f"q2:active:{day.replace('-', '')}"))
        if not syms:
            return {}
        pipe = r.pipeline()
        for s in syms:
            pipe.hgetall(f"q2:{s}")
        out = {}
        for s, d in zip(syms, pipe.execute()):
            if not d:
                continue
            px = int(d.get("px") or 0) / 1000.0
            pc = int(d.get("pc") or 0) / 1000.0
            op = (int(d.get("a25") or 0) or int(d.get("a24") or 0)) / 1000.0
            hi = int(d.get("mx") or 0) / 1000.0
            lo = int(d.get("mn") or 0) / 1000.0
            amt = float(d.get("amt") or 0)
            if px > 0 and pc > 0:
                out[s] = {"op": op, "hi": hi, "lo": lo, "cl": px, "pc": pc,
                          "pct": (px - pc) / pc * 100.0, "amt": amt,
                          "a1a": float(d.get("a1a", -1)), "b1a": float(d.get("b1a", -1)), "_from_q2": True}
        return out
    except Exception:
        return {}


def print_redis_hot_plates(day):
    try:
        r = redis.Redis(host="127.0.0.1", port=6379, db=0, decode_responses=True, socket_timeout=2)
        hp_keys = sorted(r.scan_iter(match=f"core:cache:data:hot_plates:{day}:sha256-*", count=500))
        snaps = []
        for k in hp_keys:
            try:
                obj = json.loads(r.get(k))
                ts = str(obj.get("as_of") or obj.get("captured_at") or "")
                rows = obj.get("rows", [])
                if ts and rows:
                    snaps.append((ts[11:19], rows))
            except Exception:
                pass
        if not snaps:
            return
        snaps.sort(key=lambda x: x[0])
        print("  [盘中热板轮动时间轴 (Redis hot_plates)]")
        for target in ["09:21", "09:35", "09:45", "11:25", "13:30", "15:10"]:
            cands = [x for x in snaps if x[0].startswith(target)]
            if cands:
                ts, rows = cands[-1]
                top4 = [(x.get("name"), round(float(x.get("change_pct") or 0), 2), x.get("strength")) for x in rows[:4]]
                print(f"    {ts}: {top4}")
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="Cobra intraday multi-factor forensic tape review (read-only)")
    parser.add_argument("--days", help="Comma-separated YYYY-MM-DD list, e.g. 2026-12-04,2026-12-07")
    parser.add_argument("--recent", type=int, default=0, help="Review last N trading days in daily_kline_v1")
    args = parser.parse_args()

    reader = TDReader(config=TD_CFG)
    names, _ = adapters._live_names(TD_CFG, None)
    conn = connect_td()
    cur = conn.cursor()

    # Determine available trading dates (include intraday auction_snapshot_v2 date before 15:05 kline arrives)
    cur.execute("SELECT DISTINCT ts FROM core_data.daily_kline_v1 WHERE ts >= '2026-10-01 00:00:00' ORDER BY ts")
    avail_set = {str(r[0])[:10] for r in cur.fetchall()}
    try:
        cur.execute("SELECT LAST(trade_date) FROM market_data1.auction_snapshot_v2")
        row_auc = cur.fetchone()
        if row_auc and row_auc[0]:
            ad_raw = str(row_auc[0])[:10]
            ad_norm = ad_raw if "-" in ad_raw else f"{ad_raw[:4]}-{ad_raw[4:6]}-{ad_raw[6:8]}"
            if len(ad_norm) == 10 and ad_norm >= "2026-10-01":
                avail_set.add(ad_norm)
    except Exception:
        pass
    avail_dates = sorted(avail_set)

    if args.days:
        target_days = [x.strip() for x in args.days.split(",") if x.strip()]
    elif args.recent > 0:
        target_days = avail_dates[-args.recent:]
    else:
        target_days = [avail_dates[-1]]

    # Ensure 15 trading days warmup before earliest target day for TRUE streak computation
    earliest = min(target_days)
    idx_e = avail_dates.index(earliest) if earliest in avail_dates else max(0, len(avail_dates) - 1)
    start_k = avail_dates[max(0, idx_e - 15)]
    end_k = max(target_days)

    cur.execute(
        f"SELECT ts, symbol, open, high, low, close, pre_close, amount_yuan "
        f"FROM core_data.daily_kline_v1 WHERE ts >= '{start_k} 00:00:00' AND ts <= '{end_k} 23:59:59' ORDER BY ts"
    )
    k_by_day = defaultdict(dict)
    kdates = []
    for ts, s, op, hi, lo, cl, pc, amt in cur.fetchall():
        d = str(ts)[:10]
        sym = str(s).zfill(6)
        if not kdates or kdates[-1] != d:
            if d not in kdates:
                kdates.append(d)
        if pc and pc > 0 and cl and cl > 0:
            k_by_day[d][sym] = {
                "op": float(op or 0), "hi": float(hi or 0), "lo": float(lo or 0),
                "cl": float(cl), "pc": float(pc), "pct": (cl - pc) / pc * 100.0,
                "amt": float(amt or 0),
            }
    kdates.sort()

    # Fallback to live Redis q2:* if a requested day (e.g. intraday today) is not yet in daily_kline_v1
    for d in target_days:
        if not k_by_day.get(d):
            q2_live = load_redis_q2(d)
            if q2_live:
                k_by_day[d] = q2_live
                if d not in kdates:
                    kdates.append(d)
    kdates.sort()

    # Load DDE & limit_up_detail_v1 themes
    dde_by_day = defaultdict(dict)
    cur.execute(
        f"SELECT ts, symbol, ddje FROM core_data.daily_dde_v1 "
        f"WHERE ts >= '{start_k} 00:00:00' AND ts <= '{end_k} 23:59:59'"
    )
    for ts, s, val in cur.fetchall():
        dde_by_day[str(ts)[:10]][str(s).zfill(6)] = float(val or 0)

    th_map = defaultdict(dict)
    cur.execute(
        f"SELECT ts, symbol, theme FROM core_data.limit_up_detail_v1 "
        f"WHERE ts >= '{start_k} 00:00:00' AND ts <= '{end_k} 23:59:59'"
    )
    for ts, s, th in cur.fetchall():
        th_map[str(ts)[:10]][str(s).zfill(6)] = str(th or "")

    # Compute TRUE LU / Broken / LD & TRUE consecutive streak directly from daily_kline_v1
    lu_flag, brk_flag, ld_flag = defaultdict(set), defaultdict(set), defaultdict(set)
    streak = defaultdict(dict)
    for i, d in enumerate(kdates):
        prev_d = kdates[i - 1] if i > 0 else None
        for s, v in k_by_day[d].items():
            if is_st(names, s):
                continue
            r_lim = lim_ratio(s, False)
            lu_px = round(v["pc"] * (1 + r_lim), 2)
            ld_px = round(v["pc"] * (1 - r_lim), 2)
            if v["cl"] >= lu_px - 0.011:
                lu_flag[d].add(s)
                streak[d][s] = (streak[prev_d].get(s, 0) + 1) if prev_d else 1
            else:
                if v["hi"] >= lu_px - 0.011:
                    brk_flag[d].add(s)
                if v["cl"] <= ld_px + 0.011:
                    ld_flag[d].add(s)

    for d in target_days:
        if d not in kdates:
            print(f"\n[{d}] NO DATA AVAILABLE")
            continue
        prev_d = kdates[kdates.index(d) - 1] if kdates.index(d) > 0 else None
        print(f"\n{'=' * 92}")
        print(f"【FORENSIC REVIEW {d}】 T-1={prev_d} (LU={len(lu_flag[prev_d])} Brk={len(brk_flag[prev_d])} LD={len(ld_flag[prev_d])})")
        print(f"{'=' * 92}")

        # --- STEP 1: 09:20 -> 09:24 -> 09:25 AUCTION ---
        cur.execute(
            f"SELECT auction_tag, symbol, px_milli, chg_bp, match_amt_yuan, rest_bid_amt_yuan, rest_ask_amt_yuan "
            f"FROM market_data1.auction_snapshot_v2 WHERE ts >= '{d} 09:00:00' AND ts <= '{d} 09:26:00'"
        )
        auc = defaultdict(dict)
        for tag, sym, px, chg, mamt, rbid, rask in cur.fetchall():
            auc[str(tag)][str(sym).zfill(6)] = {
                "px": float(px or 0) / 1000.0, "pct": float(chg or 0) / 100.0,
                "mamt": float(mamt or 0), "rbid": float(rbid or 0), "rask": float(rask or 0),
            }
        t_keys = sorted(auc.keys())
        a20 = auc.get(next((k for k in t_keys if "20" in k), ""), {})
        a24 = auc.get(next((k for k in t_keys if "24" in k), ""), {})
        a25 = auc.get(next((k for k in t_keys if "25" in k), ""), {})

        print("[STEP 1] 竞价三切片演化 (09:20 → 09:24 → 09:25)")
        for lbl, ad in [("09:20", a20), ("09:24", a24), ("09:25", a25)]:
            if not ad:
                print(f"  {lbl} | (无 auction_snapshot_v2 数据)")
                continue
            valid = [v for v in ad.values() if v["px"] > 0]
            ps = sorted(v["pct"] for v in valid)
            up = sum(1 for p in ps if p > 0.001) / len(ps) * 100
            lu_l = [(v["rbid"], s) for s, v in ad.items() if not is_st(names, s) and v["pct"] >= lim_ratio(s) * 98.5 and v["rbid"] > 0]
            ld_l = [(v["rask"], s) for s, v in ad.items() if not is_st(names, s) and v["pct"] <= -lim_ratio(s) * 98.5 and v["rask"] > 0]
            ylu = [ad[s]["pct"] for s in lu_flag[prev_d] if s in ad and ad[s]["px"] > 0] if prev_d else []
            mamt = sum(v["mamt"] for v in valid) / 1e8
            print(f"  {lbl} | Up={up:4.1f}% Med={ps[len(ps)//2]:+5.2f}% | 昨涨停={avg(ylu):+5.2f}% | 封涨={len(lu_l):2d}({sum(x[0] for x in lu_l)/1e8:5.1f}亿) 核跌={len(ld_l):2d}({sum(x[0] for x in ld_l)/1e8:4.1f}亿) | 匹配={mamt:5.1f}亿")

        if prev_d and a20 and a25:
            deltas = [(a25[s]["pct"] - a20[s]["pct"], s, a20[s]["pct"], a25[s]["pct"])
                      for s in lu_flag[prev_d] if s in a20 and s in a25 and a20[s]["px"] > 0 and a25[s]["px"] > 0]
            if deltas:
                wdr = sum(1 for x in deltas if x[0] <= -3.0)
                rsh = sum(1 for x in deltas if x[0] >= 2.0)
                nuk = sum(1 for x in deltas if x[3] <= -3.0)
                print(f"  昨涨停20→25变脸: n={len(deltas):3d} Δ={avg([x[0] for x in deltas]):+.2f}pp | 撤单(≤-3pp)={wdr:2d}({wdr/len(deltas)*100:4.1f}%) | 抢筹(≥+2pp)={rsh:2d} | 核开(≤-3%)={nuk:2d}({nuk/len(deltas)*100:4.1f}%)")

        if a25:
            nukes = sorted(
                [(v["rask"] / 1e8, s, names.get(s, ""), streak[prev_d].get(s, 0) if prev_d else 0, k_by_day[d].get(s, {}).get("pct", 0))
                 for s, v in a25.items() if not is_st(names, s) and v["pct"] <= -lim_ratio(s) * 98.5 and v["rask"] > 0],
                reverse=True,
            )
            if nukes:
                print("  09:25 核跌停Top3: " + " | ".join(f"{nm}({lb}B→收{pc:+.1f}%)" for _, s, nm, lb, pc in nukes[:3]))

        # --- STEP 2: MINUTE-BY-MINUTE POST-OPEN (09:30 -> 09:45) ---
        snaps = {c: adapters._ticks(reader, d, c) for c in CUTS}
        s45_ref = snaps["09:45:30"] or snaps["09:45:00"]
        if snaps["09:30:10"]:
            for s_q, r_q in snaps["09:30:10"].items():
                if s_q in k_by_day[d] and k_by_day[d][s_q].get("_from_q2"):
                    om = float(r_q.get("o_milli") or 0) / 1000.0
                    if om > 0:
                        k_by_day[d][s_q]["op"] = om
        # Seasoned pool for Top50 & heavy-turnover rankings: exclude <5 prior daily bars & N/C newly listed stocks
        idx_cur = kdates.index(d)
        prior_kdates = kdates[:idx_cur]
        min_prior_bars = min(5, len(prior_kdates))
        prior_bar_cnt = Counter()
        for pd_prev in prior_kdates[-15:]:
            for sym_p in k_by_day[pd_prev]:
                prior_bar_cnt[sym_p] += 1

        def is_seasoned(sym_c):
            nm_u = str(names.get(sym_c, "")).strip().upper()
            if "ST" in nm_u or "退" in nm_u or nm_u.startswith(("N", "C")):
                return False
            return prior_bar_cnt.get(sym_c, 0) >= min_prior_bars

        raw_top50 = sorted(s45_ref.keys(), key=lambda s: -float(s45_ref[s].get("amt_yuan") or 0))[:50]
        excluded_ipos = [s for s in raw_top50 if not is_seasoned(s) and not is_st(names, s)]
        seasoned_by_amt = [s for s in sorted(s45_ref.keys(), key=lambda s: -float(s45_ref[s].get("amt_yuan") or 0)) if is_seasoned(s)]
        top50 = set(seasoned_by_amt[:50])

        print("\n[STEP 2] 开盘15分钟逐分钟宽度、量能斜率与 Top50 抽血背离 (已剔除<5日新股/ST)")
        if excluded_ipos:
            ipo_desc = ", ".join(f"{s} {names.get(s,'')}({pct_t(s45_ref[s]) or 0:+.1f}%)" for s in excluded_ipos)
            print(f"  [新股去噪提示] 已从 Top50 权重与资金榜剔除未满5日新股: {ipo_desc}")
        prev_amt = 0.0
        med_by_c = {}
        for c in CUTS:
            sd = snaps[c]
            if not sd:
                continue
            all_p, main_p, gem_p, star_p, t50_p, ylu_p = [], [], [], [], [], []
            up = lu = ld = 0
            tot_amt = 0.0
            for s, r0 in sd.items():
                p = pct_t(r0)
                if p is None:
                    continue
                all_p.append(p)
                tot_amt += float(r0.get("amt_yuan") or 0)
                if p > 0.001:
                    up += 1
                st_f = is_st(names, s)
                lm = lim_ratio(s, st_f) * 98.5
                if p >= lm and float(r0.get("av1") or 0) == 0:
                    lu += 1
                if p <= -lm and float(r0.get("bv1") or 0) == 0:
                    ld += 1
                if s.startswith("30"):
                    gem_p.append(p)
                elif s.startswith("68"):
                    star_p.append(p)
                elif s.startswith(("00", "60")):
                    main_p.append(p)
                if s in top50:
                    t50_p.append(p)
                if prev_d and s in lu_flag[prev_d]:
                    ylu_p.append(p)
            all_p.sort()
            med = all_p[len(all_p) // 2]
            med_by_c[c] = med
            t50_m = avg(t50_p)
            damt = (tot_amt - prev_amt) / 1e8 if prev_amt else tot_amt / 1e8
            prev_amt = tot_amt
            print(f"  {c[:8]} | Up={up/len(all_p)*100:4.1f}% Med={med:+5.2f}% | 主:{avg(main_p):+5.2f} 创:{avg(gem_p):+5.2f} 科:{avg(star_p):+5.2f} | Top50:{t50_m:+5.2f}%(背离{t50_m-med:+5.2f}) 昨涨:{avg(ylu_p):+5.2f}% | LU={lu:2d} LD={ld:2d} | +Amt={damt:6.1f}亿")

        # --- STEP 3: HEAVY-TURNOVER OPENING CAPITAL FLOW ---
        print("\n[STEP 3] 开盘大成交资金取证 (09:30→09:35 抢筹/砸盘 在 09:35→09:45 的接力与拐点元凶)")
        s30, s35, s45 = snaps["09:30:10"], snaps["09:35:00"], s45_ref
        surge, dumps, rev_dump, rev_buy = [], [], [], []
        peak_cands = [c for c in ["09:31:00", "09:33:00", "09:35:00"] if c in med_by_c]
        if not peak_cands or not s30 or not s35 or not s45:
            print("  (无 09:30~09:45 连续竞价分笔数据)")
            spk = {}
            peak_c = "N/A"
        else:
            peak_c = max(peak_cands, key=lambda c: med_by_c[c])
            spk = snaps[peak_c]

        for s, r45 in s45.items():
            if not is_seasoned(s):
                continue
            if s not in s30 or s not in s35 or s not in spk:
                continue
            p30, p35, ppk, p45 = pct_t(s30[s]), pct_t(s35[s]), pct_t(spk[s]), pct_t(r45)
            if None in (p30, p35, ppk, p45):
                continue
            a30 = float(s30[s].get("amt_yuan") or 0)
            a35 = float(s35[s].get("amt_yuan") or 0)
            apk = float(spk[s].get("amt_yuan") or 0)
            a45 = float(r45.get("amt_yuan") or 0)
            da1 = max(0.0, a35 - a30) / 1e8
            da_pk = max(0.0, a45 - apk) / 1e8
            da_all = max(0.0, a45 - a30) / 1e8
            pc_cls = k_by_day[d].get(s, {}).get("pct", 0.0)
            nm = names.get(s, "")
            if (p35 - p30) > 1.5 and da1 >= 0.5:
                surge.append((da1 * (p35 - p30), s, nm, p30, p35, p45, p45 - p35, pc_cls, da1))
            if (p35 - p30) < -1.5 and da1 >= 0.5:
                dumps.append((da1 * (p30 - p35), s, nm, p30, p35, p45, p45 - p35, pc_cls, da1))
            if (p45 - ppk) < -1.5 and da_pk >= 0.5:
                rev_dump.append((da_pk * (ppk - p45), s, nm, ppk, p45, p45 - ppk, da_pk, pc_cls))
            if (p45 - p30) > 2.0 and da_all >= 0.8:
                rev_buy.append((da_all * (p45 - p30), s, nm, p30, p45, p45 - p30, da_all, pc_cls))

        surge.sort(reverse=True); dumps.sort(reverse=True); rev_dump.sort(reverse=True); rev_buy.sort(reverse=True)
        if surge:
            t10 = surge[:10]
            print(f"  09:30→35 抢筹Top10 在 35→45 续涨率: {sum(1 for x in t10 if x[6]>=0)}/10 (均Δ {avg([x[6] for x in t10]):+.2f}pp) | " +
                  ", ".join(f"{x[2]}({x[3]:+.1f}→{x[4]:+.1f}→45:{x[5]:+.1f}→收:{x[7]:+.1f})" for x in t10[:4]))
        if dumps:
            t10 = dumps[:10]
            print(f"  09:30→35 砸盘Top10 在 35→45 反抽率: {sum(1 for x in t10 if x[6]>0)}/10 (均Δ {avg([x[6] for x in t10]):+.2f}pp) | " +
                  ", ".join(f"{x[2]}({x[3]:+.1f}→{x[4]:+.1f}→45:{x[5]:+.1f}→收:{x[7]:+.1f})" for x in t10[:4]))
        if spk:
            print(f"  峰值({peak_c[:5]})→09:45 重仓领砸Top6: " +
                  " | ".join(f"{x[2]}({x[3]:+.1f}→{x[4]:+.1f}, 额{x[6]:.1f}亿, 收{x[7]:+.1f})" for x in rev_dump[:6]))
            print("  09:30→09:45 重仓领拉Top6: " +
                  " | ".join(f"{x[2]}({x[3]:+.1f}→{x[4]:+.1f}, 额{x[6]:.1f}亿, 收{x[7]:+.1f})" for x in rev_buy[:6]))

        # --- STEP 3b: SYMMETRIC REAL-TIME LEAD-LAG AUDIT (ZERO LOOKAHEAD, NO FULL-DAY AMT) ---
        trough_cands = [c for c in ["09:31:00", "09:33:00", "09:35:00", "09:38:00", "09:40:00"] if c in med_by_c]
        if trough_cands and s30 and s35 and s45:
            trough_c = min(trough_cands, key=lambda c: med_by_c[c])
            strough = snaps[trough_c]
            med45 = med_by_c.get("09:45:30", med_by_c.get("09:45:00", 0.0))
            med_tr = med_by_c[trough_c]
            is_v_day = (med45 - med_tr >= 0.40) and (trough_c >= "09:35:00")
            dump_end_c = trough_c if is_v_day else "09:45:00"
            s_dump_end = snaps[dump_end_c] or s45

            # Strictly real-time (PIT) top-50 turnover pools at trough / dump_end / 09:45 (never full-day amt)
            rt_trough_top50 = [
                s for s in sorted(strough.keys(), key=lambda x: -float(strough[x].get("amt_yuan") or 0))
                if is_seasoned(s)
            ][:50]
            rt_dump_top50 = [
                s for s in sorted(s_dump_end.keys(), key=lambda x: -float(s_dump_end[x].get("amt_yuan") or 0))
                if is_seasoned(s)
            ][:50]
            rt_45_top50 = seasoned_by_amt[:50]
            # Include yesterday's top5 broken boards in the dump watch pool for cross-day nuke tracking
            ybrk_watch = sorted(
                [(k_by_day[prev_d].get(s, {}).get("amt", 0.0), s) for s in (brk_flag[prev_d] if prev_d else ())],
                reverse=True,
            )[:5] if prev_d else []
            rt_pool = sorted(set(rt_trough_top50) | set(rt_dump_top50) | set(rt_45_top50) | {s for _, s in ybrk_watch})

            if rt_pool:
                in_clause = ",".join(f"'{s}'" for s in rt_pool)
                cur.execute(
                    f"SELECT symbol, ts, px_milli, pc_milli, amt_yuan "
                    f"FROM market_data1.stock_tick_v2 "
                    f"WHERE ts >= '{d} 09:30:00' AND ts <= '{d} 09:45:59' AND symbol IN ({in_clause})"
                )
                sec_by_s = defaultdict(list)
                for sym_r, ts_r, px_r, pc_r, amt_r in cur.fetchall():
                    if px_r and pc_r:
                        sec_by_s[str(sym_r).zfill(6)].append(
                            (str(ts_r)[11:19], (float(px_r) - float(pc_r)) / float(pc_r) * 100.0, float(amt_r or 0) / 1e8)
                        )
                for sym_k in sec_by_s:
                    sec_by_s[sym_k].sort()

                def _is_defensive_seesaw(nm_s):
                    return any(k in nm_s for k in ("银行", "电力", "石油", "石化", "神华", "移动", "电信", "联通", "保险", "人寿", "平安", "水电", "高速", "公路", "港口", "铁路"))

                def _sec_at(arr_s, cut_s):
                    pv, av = None, 0.0
                    for t0, p0, a0 in arr_s:
                        if t0 <= cut_s:
                            pv, av = p0, a0
                        else:
                            break
                    return pv, av

                # [正] 谷底逆势主动进攻大票先锋 (严格取 trough_c 当下实时成交Top50 + 去防御跷跷板)
                pioneers = []
                for s in rt_trough_top50:
                    nm = names.get(s, "")
                    if _is_defensive_seesaw(nm):
                        continue
                    arr_s = sec_by_s.get(s)
                    if not arr_s:
                        continue
                    p_tr, a_tr = _sec_at(arr_s, trough_c)
                    p_45, a_45 = _sec_at(arr_s, "09:45:00")
                    if p_tr is None or p_45 is None:
                        continue
                    # Must be genuinely leading green at trough AND not collapsing once market recovers
                    if p_tr >= 0.8 and (p_45 >= p_tr - 0.5 or p_45 >= 2.0) and a_tr >= 1.5:
                        red_ok = "-"
                        for idx_t, (t0, p0, _) in enumerate(arr_s):
                            if p0 > 0.05 and all(p2 > -0.25 for _, p2, _ in arr_s[idx_t:]):
                                red_ok = t0
                                break
                        p2_ts = next((t0 for t0, p0, _ in arr_s if p0 >= 2.0), "-")
                        pc_cls = k_by_day[d].get(s, {}).get("pct", 0.0)
                        pioneers.append((p_tr * a_tr, s, nm, red_ok, p2_ts, p_tr, a_tr, p_45, a_45, pc_cls))
                pioneers.sort(reverse=True)

                # [反-A] 盘中主动反手砸盘冲量 (自动锚定 V型日 09:30→谷底 或 回落日 峰顶→09:45)
                # [反-B] 大票秒级最早砸穿 -5% 核按钮第一枪
                act_dumps, early_nukes = [], []
                dump_watch_set = set(rt_dump_top50) | set(rt_45_top50) | {s for _, s in ybrk_watch}
                for s in dump_watch_set:
                    arr_s = sec_by_s.get(s)
                    if not arr_s:
                        continue
                    p30_s, a30_s = _sec_at(arr_s, "09:30:10")
                    p_pk_s, _ = _sec_at(arr_s, peak_c)
                    p_ed_s, a_ed_s = _sec_at(arr_s, dump_end_c)
                    p45_s, a45_s = _sec_at(arr_s, "09:45:00")
                    if None in (p30_s, p_ed_s, p45_s):
                        continue
                    # Max price before dump_end_c in tick stream captures intraday high-to-dump (e.g. 东华软件 +10.1%→+4.2%)
                    win_ticks = [(t0, p0) for t0, p0, _ in arr_s if t0 <= dump_end_c]
                    max_p_win = max(p0 for _, p0 in win_ticks) if win_ticks else max(p30_s, p_pk_s or p30_s)
                    max_t_win = next((t0 for t0, p0 in win_ticks if p0 == max_p_win), "09:30:10")
                    active_drop = p_ed_s - max_p_win
                    m5_ts = next((t0 for t0, p0, _ in arr_s if p0 <= -5.0), "-")
                    pc_cls = k_by_day[d].get(s, {}).get("pct", 0.0)
                    nm = names.get(s, "")
                    if active_drop <= -2.0 and a_ed_s >= 3.0:
                        act_dumps.append((abs(active_drop) * a_ed_s, s, nm, max_p_win, max_t_win[:5], p_ed_s, active_drop, a_ed_s, p45_s, pc_cls))
                    if m5_ts != "-" and a45_s >= 4.0:
                        early_nukes.append((m5_ts, -a45_s, s, nm, p30_s, p_ed_s, p45_s, a45_s, pc_cls))
                act_dumps.sort(reverse=True)
                early_nukes.sort()

                print(f"  [3a-正] 谷底({trough_c[:5]} Med={med_tr:+.2f}%) 实时Top50 逆势主动进攻大票先锋 (去防御跷跷板):")
                if pioneers:
                    for _, s, nm, rok, p2t, ptr, atr, p45v, a45v, cls_p in pioneers[:6]:
                        print(f"    {s} {nm:6s} | 稳红:{rok} 破+2%:{p2t} | {trough_c[:5]}:{ptr:+5.1f}%({atr:4.1f}亿) → 45:{p45v:+5.1f}%({a45v:4.1f}亿) | 收:{cls_p:+5.1f}%")
                else:
                    print("    (谷底实时Top50中无满足主动进攻条件的非防御大票)")

                win_lbl = f"09:30→谷底{dump_end_c[:5]}(V型防洗白)" if is_v_day else f"高点→09:45(单边回落)"
                print(f"  [3b-反] 实时大票主动反手砸盘元凶Top6 [{win_lbl}]:")
                for _, s, nm, mxp, mxt, ped, adrp, aed, p45v, cls_p in act_dumps[:6]:
                    print(f"    {s} {nm:6s} | 高点({mxt}):{mxp:+5.1f}% → {dump_end_c[:5]}:{ped:+5.1f}% (主动回撤{adrp:+5.1f}pp, 额{aed:4.1f}亿) | 45:{p45v:+5.1f}% 收:{cls_p:+5.1f}%")

                if early_nukes:
                    print("  [3c-反] 实时大票秒级最早砸穿-5% 核按钮第一枪Top6 (45额≥4亿):")
                    for m5t, _, s, nm, p30v, ped, p45v, a45v, cls_p in early_nukes[:6]:
                        print(f"    {s} {nm:6s} | 破-5%:{m5t} | 30:{p30v:+5.1f}%→{dump_end_c[:5]}:{ped:+5.1f}%→45:{p45v:+5.1f}% (额{a45v:4.1f}亿) | 收:{cls_p:+5.1f}%")

        # --- STEP 4: TRUE HIGH-BOARD, YEST BROKEN BOARDS, YEST HOT PLATES & 4 COHORTS ---
        print("\n[STEP 4] 真实连板高标、昨日炸板大票、昨日热板接力与四大族群演化")
        if prev_d:
            s31 = snaps["09:31:00"]
            fmt = lambda x: f"{x:+5.1f}" if x is not None else "  N/A"
            y3b = sorted([(lb, s) for s, lb in streak[prev_d].items() if lb >= 3], reverse=True)
            if not y3b:
                y3b = sorted([(lb, s) for s, lb in streak[prev_d].items() if lb >= 2], reverse=True)
            print("  [4a. 昨日高标变脸轨迹 20→24→25 | 31→35→45 | 收]")
            for lb, s in y3b[:6]:
                th = th_map[prev_d].get(s, "")[:10]
                p20 = a20.get(s, {}).get("pct")
                p24 = a24.get(s, {}).get("pct")
                p25 = a25.get(s, {}).get("pct")
                p31 = pct_t(s31.get(s, {}))
                p35 = pct_t(s35.get(s, {}))
                p45 = pct_t(s45.get(s, {}))
                pc_cls = k_by_day[d].get(s, {}).get("pct")
                end_tag = f"晋级{lb+1}B" if s in lu_flag[d] else ("核跌停" if s in ld_flag[d] else ("炸板" if s in brk_flag[d] else "断板"))
                print(f"    {lb}B {s} {names.get(s,''):6s}[{th:10s}]: 20:{fmt(p20)} 24:{fmt(p24)} 25:{fmt(p25)} | 31:{fmt(p31)} 35:{fmt(p35)} 45:{fmt(p45)} | 收:{fmt(pc_cls)}({end_tag})")

            # 4b. Yesterday's Broken Boards Top 5 by yesterday's turnover
            ybrk_top = sorted(
                [(k_by_day[prev_d].get(s, {}).get("amt", 0.0) / 1e8, s) for s in brk_flag[prev_d]],
                reverse=True,
            )[:5]
            if ybrk_top:
                print(f"  [4b. 昨日炸板大票Top5今日演化 (共{len(brk_flag[prev_d])}只炸板)]")
                for yamt, s in ybrk_top:
                    p20 = a20.get(s, {}).get("pct")
                    p25 = a25.get(s, {}).get("pct")
                    p35 = pct_t(s35.get(s, {}))
                    p45 = pct_t(s45.get(s, {}))
                    pc_cls = k_by_day[d].get(s, {}).get("pct")
                    tag = "反包板" if s in lu_flag[d] else ("核跌停" if s in ld_flag[d] else "未反包")
                    print(f"    {s} {names.get(s,''):6s}(昨额{yamt:4.1f}亿): 20:{fmt(p20)} 25:{fmt(p25)} | 35:{fmt(p35)} 45:{fmt(p45)} | 收:{fmt(pc_cls)}({tag})")

            # 4c. Yesterday's Hot Themes (from yesterday's limit_up_detail_v1 clusters + Redis hot_plates if available)
            th_groups = defaultdict(list)
            for s, th in th_map[prev_d].items():
                if not th:
                    continue
                key_th = th.split("+")[0].split("(")[0].strip()
                if key_th:
                    th_groups[key_th].append(s)
            top_ths = sorted(th_groups.items(), key=lambda kv: -len(kv[1]))[:5]
            if top_ths:
                print("  [4c. 昨日涨停热板今日接力演化 (按昨日涨停主线归类)]")
                for th_name, slist in top_ths:
                    p25s = [a25[s]["pct"] for s in slist if s in a25 and a25[s]["px"] > 0]
                    p35s = [pct_t(s35[s]) for s in slist if s in s35 and pct_t(s35[s]) is not None]
                    p45s = [pct_t(s45[s]) for s in slist if s in s45 and pct_t(s45[s]) is not None]
                    pcs = [k_by_day[d][s]["pct"] for s in slist if s in k_by_day[d]]
                    lu_c = sum(1 for s in slist if s in lu_flag[d])
                    ld_c = sum(1 for s in slist if s in ld_flag[d])
                    print(f"    {th_name:12s}(昨板{len(slist):2d}只): 25:{avg(p25s):+5.2f}% → 35:{avg(p35s):+5.2f}% → 45:{avg(p45s):+5.2f}% → 收:{avg(pcs):+5.2f}% | 晋级={lu_c} 跌停={ld_c}")

            # 4d. Yesterday's Redis hot_plates Top 5 (if cached) vs today's hot_plates change
            try:
                r_hp = redis.Redis(host="127.0.0.1", port=6379, db=0, decode_responses=True, socket_timeout=2)
                prev_hp_ks = sorted(r_hp.scan_iter(match=f"core:cache:data:hot_plates:{prev_d}:sha256-*", count=500))
                cur_hp_ks = sorted(r_hp.scan_iter(match=f"core:cache:data:hot_plates:{d}:sha256-*", count=500))
                if prev_hp_ks and cur_hp_ks:
                    prev_rows = json.loads(r_hp.get(prev_hp_ks[-1])).get("rows", [])[:5]
                    cur_rows = {x.get("name"): x for x in json.loads(r_hp.get(cur_hp_ks[-1])).get("rows", [])}
                    if prev_rows:
                        parts = []
                        for x in prev_rows:
                            nm = x.get("name")
                            pp = round(float(x.get("change_pct") or 0), 2)
                            cp = round(float(cur_rows[nm].get("change_pct") or 0), 2) if nm in cur_rows else None
                            parts.append(f"{nm}(昨{pp:+.2f}%→今{f'{cp:+.2f}%' if cp is not None else 'N/A'})")
                        print("  [4d. 昨日开盘啦Top5热板今日表现]: " + " | ".join(parts))
            except Exception:
                pass

            print("  [4e. 四大族群整体反馈]")
            for gname, slist in [
                ("昨2B+高标", [s for s, lb in streak[prev_d].items() if lb >= 2]),
                ("昨1B首板 ", [s for s, lb in streak[prev_d].items() if lb == 1]),
                ("昨炸板   ", list(brk_flag[prev_d])),
                ("昨跌停   ", list(ld_flag[prev_d])),
            ]:
                p25s, p45s, pcs, ocs = [], [], [], []
                lu_c = ld_c = big_l = 0
                for s in slist:
                    v = k_by_day[d].get(s)
                    if not v or v["op"] <= 0:
                        continue
                    op_p = (v["op"] - v["pc"]) / v["pc"] * 100.0
                    oc = (v["cl"] - v["op"]) / v["op"] * 100.0
                    p25s.append(op_p); pcs.append(v["pct"]); ocs.append(oc)
                    if s in s45 and pct_t(s45[s]) is not None:
                        p45s.append(pct_t(s45[s]))
                    if s in lu_flag[d]:
                        lu_c += 1
                    if s in ld_flag[d]:
                        ld_c += 1
                    if oc <= -5.0:
                        big_l += 1
                n = len(pcs)
                print(f"    {gname}(n={n:3d}): 25:{avg(p25s):+5.2f}% → 45:{avg(p45s):+5.2f}% → 收:{avg(pcs):+5.2f}% | O→C:{avg(ocs):+5.2f}% | 封={lu_c:3d} 跌={ld_c:2d} 大面={big_l:2d}({big_l/n*100 if n else 0:3.0f}%)")

        # --- STEP 5: CLOSE & DDE & REDIS HOT PLATES CROSS-CHECK ---
        kd = k_by_day[d]
        all_c = sorted(v["pct"] for v in kd.values())
        up_c = sum(1 for p in all_c if p > 0.001) / len(all_c) * 100
        tot_amt = sum(v["amt"] for v in kd.values())
        dd = dde_by_day.get(d, {})
        print("\n[STEP 5] 收盘终局与 DDE 资金交叉验证")
        print(f"  15:00 终盘: Up={up_c:4.1f}% Med={all_c[len(all_c)//2]:+5.2f}% | 非ST LU={len(lu_flag[d]):3d} Brk={len(brk_flag[d]):2d}({len(brk_flag[d])/(len(lu_flag[d])+len(brk_flag[d]))*100 if (lu_flag[d] or brk_flag[d]) else 0:4.1f}%) LD={len(ld_flag[d]):2d} | 跌≤-5%={sum(1 for p in all_c if p<=-5)} | 额={tot_amt/1e8:,.0f}亿")
        print(f"  真实连板梯队: {dict(sorted(Counter(streak[d].values()).items(), reverse=True))}")
        if dd:
            top50_d = set(sorted(kd.keys(), key=lambda s: -kd[s]["amt"])[:50])
            tot_dde = sum(dd.values())
            t50_dde = sum(dd.get(s, 0) for s in top50_d)
            ds = sorted([(v, s) for s, v in dd.items() if s in kd], reverse=True)
            print(f"  DDE净额: 总={tot_dde/1e8:+.1f}亿 (Top50={t50_dde/1e8:+.1f}亿 / 其余={(tot_dde-t50_dde)/1e8:+.1f}亿)")
            print("  主力净买Top4:", [(names.get(s, s), round(v / 1e8, 1), round(kd[s]["pct"], 1)) for v, s in ds[:4]])
            print("  主力净卖Top4:", [(names.get(s, s), round(v / 1e8, 1), round(kd[s]["pct"], 1)) for v, s in ds[-4:][::-1]])
        print_redis_hot_plates(d)

    conn.close()


if __name__ == "__main__":
    main()
