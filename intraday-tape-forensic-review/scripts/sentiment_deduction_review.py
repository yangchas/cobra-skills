#!/usr/bin/env python3
"""Low-token walk-forward sentiment deduction, expectation-gap verification, and next-day forecast tool.

Strictly adheres to PIT rules:
  - Forecast for T+1 uses ONLY data <= T (never peeks at T+1).
  - 09:45 expectation-gap (surprise) uses ONLY T's sealed forecast + T+1 <= 09:45:30 fields (never close).
  - Missing fields remain None (Missing != Zero).

Modes:
  --review YYYY-MM-DD [--seal]  : Step 0 verify prior forecast vs today + Step 6 generate (& optionally seal) T+1 forecast
  --intraday YYYY-MM-DD         : Compare yesterday's sealed forecast against today's 09:45 snapshot
  --backtest [--recent 15]      : Strict walk-forward blind backtest over archived history (zero TD queries)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

RULE_VERSION = "v1.0"
CN_TZ = timezone(timedelta(hours=8))
SKILL_DIR = Path(__file__).resolve().parent.parent
CORE_DATA_ROOT = Path(os.environ.get("CORE_DATA_ROOT", "/home/exedev/core-data"))
EVOLUTION_LEDGER = Path(os.environ.get("EVOLUTION_LEDGER", str(SKILL_DIR / "data" / "market_evolution_ledger.jsonl")))
PROD_EVOLUTION = Path(os.environ.get("PROD_EVOLUTION_PATH", str(CORE_DATA_ROOT / "shadow_strategies" / "market_evolution_history.jsonl")))
EXTREME_CSV_42D = Path(os.environ["EXTREME_CSV_42D"]) if os.environ.get("EXTREME_CSV_42D") else None
DEDUCTION_LEDGER = Path(os.environ.get("DEDUCTION_LEDGER", str(SKILL_DIR / "data" / "sentiment_deduction_ledger.jsonl")))


def _f(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        x = float(val)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def _fmt(val: float | None, fmt: str = "+.2f", suffix: str = "") -> str:
    return f"{format(val, fmt)}{suffix}" if val is not None else "—"


def derive_extreme_tag(row: dict[str, Any]) -> str:
    """Derive 09:45 extreme radar tag strictly matching production market_evolution.py (Missing != Zero)."""
    if row.get("extreme_radar_tag") in ("BOT_CLEAR", "FAKE_BOT", "TOP_DUMP_EXTREME", "NONE"):
        return str(row["extreme_radar_tag"])
    ld_pry = _f(row.get("core_ld_pry_w"))
    ld_rat = _f(row.get("ld_peak_pry_ratio"))
    if ld_rat is None:
        pk, l45 = _f(row.get("peak_ld_35_38")), _f(row.get("ld45"))
        if pk is not None and l45 is not None:
            ld_rat = max(0.0, pk - l45) / max(pk, 5.0)
    yld = _f(row.get("yld_45"))
    if yld is None:
        yld = _f(row.get("old_ld_bleed_45"))
    dump_vn = _f(row.get("active_dump_impulse_volnorm"))
    med45 = _f(row.get("med45"))
    med_tr = _f(row.get("med_trough"))
    if med_tr is None:
        ms = [_f(row.get(k)) for k in ("med31", "med33", "med35", "med38")]
        ms = [m for m in ms if m is not None]
        med_tr = min(ms) if ms else None
    med_reb = (med45 - med_tr) if (med45 is not None and med_tr is not None) else None

    if ld_pry is not None and ld_pry >= 0.30 and ld_rat is not None and ld_rat >= 0.30 and yld is not None and yld > -2.5:
        return "BOT_CLEAR"
    if yld is not None and yld <= -5.0 and (
        (ld_pry is not None and ld_pry >= 0.30)
        or (ld_rat is not None and ld_rat >= 0.30)
        or (med_reb is not None and med_reb >= 0.50)
    ):
        return "FAKE_BOT"
    if dump_vn is not None and dump_vn <= -0.55:
        return "TOP_DUMP_EXTREME"
    return "NONE"


def load_merged_history() -> list[dict[str, Any]]:
    """Merge evolution ledger, production evolution history, and C1809 archived extreme factors without zero-filling."""
    by_day: dict[str, dict[str, Any]] = {}

    def _merge_jsonl(path: Path) -> None:
        if not path.exists():
            return
        for line in path.read_text("utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            d = str(r.get("trade_date") or "")[:10]
            if not d:
                continue
            cur = by_day.setdefault(d, {"trade_date": d})
            for k, v in r.items():
                if v is not None and v != "":
                    cur[k] = v

    # Base: skill ledger -> overlay production history (latest live fields including C1811 extreme_radar_*)
    _merge_jsonl(EVOLUTION_LEDGER)
    _merge_jsonl(PROD_EVOLUTION)

    # Overlay archived 42-day extreme columns ONLY where not already present in production history
    if EXTREME_CSV_42D and EXTREME_CSV_42D.is_file():
        for r in csv.DictReader(EXTREME_CSV_42D.open("r", encoding="utf-8")):
            d = str(r.get("date") or "")[:10]
            if not d:
                continue
            cur = by_day.setdefault(d, {"trade_date": d})
            for k in (
                "core_ld_pry_w", "core_lu_crack_w", "core_deep_cnt", "core_pry_cnt",
                "core_high_cnt", "core_crack_cnt", "ld_peak_pry_ratio",
                "active_dump_impulse", "active_dump_impulse_volnorm", "mkt_roll20_amp",
                "med_trough", "old_ld_bleed_45", "y_fwd1d_mkt", "name_pit_tier",
            ):
                if cur.get(k) is None and r.get(k) not in (None, ""):
                    cur[k] = _f(r[k]) if k != "name_pit_tier" else r[k]
            # Fill missing 10-29 core fields carefully without confusing stock-count close_up with close_up_pct
            if cur.get("up45") is None and r.get("up45") not in (None, ""):
                cur["up45"] = _f(r["up45"])
            if cur.get("med45") is None and r.get("med45") not in (None, ""):
                cur["med45"] = _f(r["med45"])
            if cur.get("y_intraday_45_c") is None and r.get("y_intraday_45_c") not in (None, ""):
                cur["y_intraday_45_c"] = _f(r["y_intraday_45_c"])
            if cur.get("close_lu") is None and r.get("close_lu") not in (None, ""):
                cur["close_lu"] = int(float(r["close_lu"]))
            if cur.get("close_ld") is None and r.get("close_ld") not in (None, ""):
                cur["close_ld"] = int(float(r["close_ld"]))
            if cur.get("close_up") is None and r.get("close_up") not in (None, "") and r.get("snapshot_count") not in (None, ""):
                sc = _f(r["snapshot_count"])
                cu = _f(r["close_up"])
                if sc and sc > 0 and cu is not None:
                    cur["close_up"] = round(cu / sc * 100.0, 2)
                    cur["close_up_source"] = "extreme_count_ratio_approx"

    rows = [by_day[d] for d in sorted(by_day)]
    for row in rows:
        row["extreme_tag"] = derive_extreme_tag(row)
    return rows


def predict_next_day(row_t: dict[str, Any]) -> dict[str, Any]:
    """Strictly causal forecast for T+1 using ONLY data <= T (post-close EOD state)."""
    d = row_t["trade_date"]
    up_c = _f(row_t.get("close_up"))
    lu_c = _f(row_t.get("close_lu"))
    ld_c = _f(row_t.get("close_ld"))
    aft = _f(row_t.get("y_intraday_45_c"))
    dist = _f(row_t.get("eod_distress_score"))
    streak = _f(row_t.get("distress_worsening_streak"))
    trap = row_t.get("eod_was_bull_trap")
    wdr = _f(row_t.get("ylu_withdraw_rate"))
    dump_vn = _f(row_t.get("active_dump_impulse_volnorm"))
    ext = row_t.get("extreme_tag") or "NONE"

    # Low-DOF 4-state macro sentiment cycle v1.0 (strictly causal <= T)
    if (up_c is not None and up_c >= 75.0 and lu_c is not None and lu_c >= 75) or (
        ext == "BOT_CLEAR" and aft is not None and aft >= 1.5
    ):
        regime = "CLIMAX_DIVERGE"
        base_script = "普反/高潮次日天然分歧：昨日先手获利盘集中兑现，后排首板大概率冲高回落，重去弱留强"
        pos_rule = "09:25 昨涨停撤单<50% 且 09:45 Up>=60% + 无抽血(div45<3.5) + 无反手砸盘(vn>-0.45) + 非FAKE_BOT"
        neg_rule = "09:45 抽血(div45>=3.5) 或 无承接反手砸盘(vn<=-0.55且非洗盘) 或 FAKE_BOT 或 高撤单(>=70%)且Up45<45%"
        cap_hint = "40%~60%（避开09:30盲追后排，等09:35~09:45分歧落地看前排核心）"
    elif (ld_c is not None and ld_c >= 35) or (
        streak is not None and streak >= 2 and dist is not None and dist >= 0.65
    ):
        regime = "ICE_CLEAR_WATCH"
        base_script = "真实恐慌冰点待出清：早盘大概率惯性下杀恐慌，紧盯旧跌停是否止血与大票触跌停翘板"
        pos_rule = "触发 BOT_CLEAR 真出清，或非FAKE_BOT前提下 09:45 Up>=55% + 无抽血 + (昨跌停>-2.5% 或 V+>=20 或 hp45>=25亿)"
        neg_rule = "触发 FAKE_BOT 假出清，或昨跌停仍<=-5%深水核杀且 Up45<40%（半山腰继续阴跌）"
        cap_hint = "0%~30% 防御起步，仅在确认 BOT_CLEAR/真出清放量走V时右侧加档"
    elif (
        trap in (1, True)
        or (wdr is not None and wdr >= 65.0 and dist is not None and dist >= 0.50)
        or (dump_vn is not None and dump_vn <= -0.55 and aft is not None and aft <= -0.5)
    ):
        regime = "TRAP_RETREAT"
        base_script = "骗炮/反手派发后的退潮防闷杀：空头惯性主导，警惕早盘假反抽诱多"
        pos_rule = "触发 BOT_CLEAR 真出清，或非FAKE_BOT前提下 09:45 Up>=55% + 无抽血 + hp45>=25亿真资金回流"
        neg_rule = "触发 FAKE_BOT 或 无承接反手砸盘(vn<=-0.55且非洗盘) 或 昨跌停<=-5%且Up45<40%"
        cap_hint = "0%~20% 严控防守，宁可踏空不接飞刀"
    else:
        regime = "ROTATION_NEUTRAL"
        base_script = "常态轮动(无方向优势)：无明显冰点或高潮，按主线资金承接做去弱留强，严防突发性抽血或反手砸盘"
        pos_rule = "09:45 Up>=60% + hp45>=25亿 + 无抽血(div45<3.5) + 无反手砸盘"
        neg_rule = "09:45 抽血(div45>=3.5) 或 无承接反手砸盘(vn<=-0.55且非洗盘) 或 FAKE_BOT 或 撤单>=70%且Up45<45%"
        cap_hint = "40%~60% 围绕主线前排核心轮动，不赌单边"

    return {
        "rule_version": RULE_VERSION,
        "from_date": d,
        "forecast_regime": regime,
        "base_script": base_script,
        "pos_surprise_rule": pos_rule,
        "neg_surprise_rule": neg_rule,
        "cap_hint": cap_hint,
        "t_context": {
            "close_up_pct": up_c,
            "close_lu": lu_c,
            "close_ld": ld_c,
            "y_intraday_45_c": aft,
            "eod_distress_score": dist,
            "eod_was_bull_trap": trap,
            "ylu_withdraw_rate": wdr,
            "extreme_tag": ext,
            "active_dump_impulse_volnorm": dump_vn,
        },
    }


def classify_0945_surprise(forecast: dict[str, Any], snap_t1: dict[str, Any]) -> tuple[str, list[str]]:
    """Strictly causal 09:45 expectation-gap classification v1.0 (ONLY T forecast + T+1 <=09:45:30 fields).

    v1.0 structural rules:
      1) FAKE_BOT is a hard veto -> always NEG_SURPRISE.
      2) Strong-market wash shakeout exemption (ld45 <= 2 & hp45 >= 25亿 & clean_div45 < 3.5 & non-FAKE_BOT)
         separates supported washouts (WASH_SHAKEOUT) from unsupported dumps (NEG_SURPRISE).
      3) BOT_CLEAR confirms POS_SURPRISE under ICE_CLEAR_WATCH / TRAP_RETREAT.
    """
    regime = forecast["forecast_regime"]
    up45 = _f(snap_t1.get("up45"))
    div45 = _f(snap_t1.get("clean_div45"))
    yld = _f(snap_t1.get("yld_45"))
    if yld is None:
        yld = _f(snap_t1.get("old_ld_bleed_45"))
    reb = _f(snap_t1.get("rebound_trough_to_45"))
    hp45 = _f(snap_t1.get("hp_45_top5_net_yi"))
    wdr = _f(snap_t1.get("ylu_withdraw_rate"))
    dump_vn = _f(snap_t1.get("active_dump_impulse_volnorm"))
    ld45 = _f(snap_t1.get("ld45"))
    ext = snap_t1.get("extreme_tag") or derive_extreme_tag(snap_t1)

    reasons: list[str] = []
    no_bleed = div45 is None or div45 < 3.5
    has_wash_support = (
        ext != "FAKE_BOT"
        and no_bleed
        and ld45 is not None and ld45 <= 2
        and hp45 is not None and hp45 >= 25.0
    )

    # 1. Hard negative veto first: FAKE_BOT can NEVER be POS_SURPRISE or WASH_SHAKEOUT
    if ext == "FAKE_BOT":
        reasons.append(f"触发FAKE_BOT假出清(昨跌停45={_fmt(yld, '+.2f', '%')})")
        return "NEG_SURPRISE", reasons

    # 2. Check NEG_SURPRISE vs WASH_SHAKEOUT
    if regime in ("ROTATION_NEUTRAL", "MAIN_RELAY", "CLIMAX_DIVERGE"):
        bleed_hit = div45 is not None and div45 >= 3.5
        dump_hit = dump_vn is not None and dump_vn <= -0.55
        wdr_weak = wdr is not None and wdr >= 70.0 and up45 is not None and up45 < 45.0
        if bleed_hit:
            reasons.append(f"大票抽血背离(clean_div45={div45:+.2f}>=3.5)")
        if dump_hit:
            reasons.append(f"反手砸盘极值(volnorm={dump_vn:+.2f}<=-0.55)")
        if wdr_weak:
            reasons.append(f"高撤单弱盘(撤单={wdr:.1f}%,Up45={up45:.1f}%)")
        if reasons:
            if not bleed_hit and has_wash_support:
                reasons.append(f"但低跌停(ld45={int(ld45)})+热板强托底(hp45={hp45:+.1f}亿)→判为强市深蹲洗盘")
                return "WASH_SHAKEOUT", reasons
            return "NEG_SURPRISE", reasons
    else:  # ICE_CLEAR_WATCH / TRAP_RETREAT
        if yld is not None and yld <= -5.0 and up45 is not None and up45 < 40.0:
            reasons.append(f"旧跌停未止血继续核杀(昨跌停45={yld:+.2f}%,Up45={up45:.1f}%)")
            return "NEG_SURPRISE", reasons
        if regime == "TRAP_RETREAT" and dump_vn is not None and dump_vn <= -0.55:
            if has_wash_support:
                reasons.append(f"反手砸盘但低跌停(ld45={int(ld45)})+热板托底(hp45={hp45:+.1f}亿)→洗盘")
                return "WASH_SHAKEOUT", reasons
            reasons.append(f"退潮中再现无承接反手砸盘(volnorm={dump_vn:+.2f})")
            return "NEG_SURPRISE", reasons

    # 3. Check POS_SURPRISE
    if regime in ("ICE_CLEAR_WATCH", "TRAP_RETREAT"):
        if ext == "BOT_CLEAR" and no_bleed:
            reasons.append(f"触发BOT_CLEAR真出清(锚点撬板={_fmt(_f(snap_t1.get('core_ld_pry_w')), '.0%')},昨跌停45={_fmt(yld, '+.2f', '%')})")
            return "POS_SURPRISE", reasons
        if up45 is not None and up45 >= 55.0 and no_bleed and (
            (yld is not None and yld > -2.5)
            or (reb is not None and reb >= 20.0)
            or (hp45 is not None and hp45 >= 25.0)
        ):
            reasons.append(f"弱剧本下早盘超预期转强(Up45={up45:.1f}%,V+={_fmt(reb, '+.1f')},昨跌停45={_fmt(yld, '+.2f', '%')})")
            return "POS_SURPRISE", reasons
    elif regime == "CLIMAX_DIVERGE":
        if (
            wdr is not None and wdr < 50.0
            and up45 is not None and up45 >= 60.0
            and no_bleed
            and (dump_vn is None or dump_vn > -0.45)
        ):
            reasons.append(f"高潮次日强势扛住分歧(撤单={wdr:.1f}%<50%,Up45={up45:.1f}%)")
            return "POS_SURPRISE", reasons
    else:  # ROTATION_NEUTRAL
        if (
            up45 is not None and up45 >= 60.0
            and hp45 is not None and hp45 >= 25.0
            and no_bleed
            and (dump_vn is None or dump_vn > -0.45)
        ):
            reasons.append(f"常态轮动强资金共振(Up45={up45:.1f}%,hp45={hp45:+.1f}亿)")
            return "POS_SURPRISE", reasons

    reasons.append("09:45实盘运行落入昨日基准剧本区间")
    return "IN_LINE", reasons


def classify_1125_midday_shift(surprise_0945: str, row_t1: dict[str, Any]) -> str | None:
    """Optional 11:25 midday check catching late regime shifts (e.g., 11-27 / 12-08 11:00 robotics surge)."""
    hp1125 = _f(row_t1.get("post45_hp_1125_top5_net_yi"))
    if hp1125 is None:
        return None
    if surprise_0945 in ("IN_LINE", "WASH_SHAKEOUT") and hp1125 >= 80.0:
        return f"LATE_SHIFT_UP(11:25 Top5净流{hp1125:+.1f}亿>=80亿,午盘换档转强)"
    if surprise_0945 == "POS_SURPRISE" and hp1125 <= 10.0:
        return f"LATE_FADE_WARN(11:25 Top5净流回落至{hp1125:+.1f}亿,防午后回落)"
    return None


def diagnose_eod_gap(forecast: dict[str, Any], surprise: str, row_t1: dict[str, Any]) -> str:
    """Post-close verification comparing T's forecast + T+1 09:45 surprise against T+1 actual afternoon."""
    aft = _f(row_t1.get("y_intraday_45_c"))
    up_c = _f(row_t1.get("close_up"))
    if aft is None:
        return "盘中未收盘(暂无午后终局)"
    if surprise == "POS_SURPRISE":
        if aft >= 0.3:
            return f"✓ 正向超预期兑现(午后{aft:+.2f}%,收涨{up_c:.1f}%)"
        return f"✗ 偏差警报：09:45似超预期但午后回落({aft:+.2f}%),需查午后资金断流/炸板"
    if surprise == "WASH_SHAKEOUT":
        if aft >= 0.0:
            return f"✓ 洗盘豁免命中(午后拉回{aft:+.2f}%,收涨{_fmt(up_c, '.1f', '%')})"
        return f"✗ 洗盘误放：虽有托底但午后转弱({aft:+.2f}%)"
    if surprise == "NEG_SURPRISE":
        if aft <= -0.3:
            return f"✓ 负向警报命中(午后继续跌{aft:+.2f}%,收涨{up_c:.1f}%)"
        return f"✗ 反向洗盘偏差：09:45显弱但午后深V反抽({aft:+.2f}%),属早盘强洗盘"
    # IN_LINE
    reg = forecast["forecast_regime"]
    if reg == "TRAP_RETREAT" and aft <= 0:
        return f"✓ 退潮剧本吻合(午后{aft:+.2f}%)"
    if reg == "CLIMAX_DIVERGE" and abs(aft) <= 1.2:
        return f"✓ 高潮分歧剧本吻合(午后{aft:+.2f}%)"
    if reg == "ICE_CLEAR_WATCH" and aft >= 1.5:
        return f"△ 冰点午后突发大修复({aft:+.2f}%),09:45尚未充分显性化"
    return f"· 符合常态推演(午后{aft:+.2f}%,收涨{_fmt(up_c, '.1f', '%')})"


def load_sealed_forecasts() -> dict[str, dict[str, Any]]:
    if not DEDUCTION_LEDGER.exists():
        return {}
    out: dict[str, dict[str, Any]] = {}
    for line in DEDUCTION_LEDGER.read_text("utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            out[rec["from_date"]] = rec
    return out


def save_sealed_forecast(rec: dict[str, Any], *, force_version_upgrade: bool = False) -> bool:
    """Append-only blind seal with immutable timestamp (never silently overwrite same-version past seals)."""
    DEDUCTION_LEDGER.parent.mkdir(parents=True, exist_ok=True)
    existing = load_sealed_forecasts()
    d = rec["from_date"]
    prev = existing.get(d)
    if prev and prev.get("rule_version") == rec.get("rule_version") and not force_version_upgrade:
        return False
    sealed = dict(rec)
    sealed["sealed_at"] = datetime.now(CN_TZ).isoformat(timespec="seconds")
    existing[d] = sealed
    lines = [json.dumps(existing[k], ensure_ascii=False) for k in sorted(existing)]
    DEDUCTION_LEDGER.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def run_backtest(rows: list[dict[str, Any]], recent: int) -> None:
    pairs = []
    for i in range(len(rows) - 1):
        t_row, t1_row = rows[i], rows[i + 1]
        fc = predict_next_day(t_row)
        surp, reasons = classify_0945_surprise(fc, t1_row)
        diag = diagnose_eod_gap(fc, surp, t1_row)
        pairs.append((t_row, t1_row, fc, surp, reasons, diag))

    print("=" * 116)
    print(f"【COBRA 情绪推演 Walk-Forward 盲测回测 ({RULE_VERSION} · 冻版基准)】 共 {len(pairs)} 对 ({rows[0]['trade_date']} → {rows[-1]['trade_date']})")
    print("=" * 116)

    def _summarize(label_fn, title: str) -> None:
        print(f"\n[{title}]")
        buckets: dict[str, list[tuple[str, float | None, float | None]]] = defaultdict(list)
        for _, t1, fc, surp, _, _ in pairs:
            key = label_fn(fc, surp)
            buckets[key].append((t1["trade_date"], _f(t1.get("y_intraday_45_c")), _f(t1.get("y_fwd1d_mkt"))))
        print(f"  {'分组':<18} {'样本(H1/H2)':>11} | {'45→收均值':>9} {'H1/H2':>15} {'正胜率':>7} {'去最佳日':>9} | {'次日fwd1d':>9}")
        for k in sorted(buckets):
            arr = buckets[k]
            h1 = [x for x in arr if x[0] <= "2026-11-06"]
            h2 = [x for x in arr if x[0] >= "2026-11-09"]
            v_all = [x[1] for x in arr if x[1] is not None]
            v_h1 = [x[1] for x in h1 if x[1] is not None]
            v_h2 = [x[1] for x in h2 if x[1] is not None]
            f_all = [x[2] for x in arr if x[2] is not None]
            m_all = sum(v_all) / len(v_all) if v_all else None
            m_h1 = sum(v_h1) / len(v_h1) if v_h1 else None
            m_h2 = sum(v_h2) / len(v_h2) if v_h2 else None
            win = (sum(1 for x in v_all if x > 0) / len(v_all) * 100) if v_all else None
            exb = (sum(v_all) - max(v_all)) / (len(v_all) - 1) if len(v_all) > 1 else None
            mf = sum(f_all) / len(f_all) if f_all else None
            print(
                f"  {k:<18} {len(arr):2d}({len(h1):2d}/{len(h2):2d})   | "
                f"{_fmt(m_all, '+6.2f', '%'):>9} {_fmt(m_h1, '+5.2f')}/{_fmt(m_h2, '+5.2f'):>6} "
                f"{_fmt(win, '5.1f', '%'):>7} {_fmt(exb, '+6.2f', '%'):>9} | {_fmt(mf, '+6.2f', '%'):>9}"
            )

    _summarize(lambda fc, _: fc["forecast_regime"], "1. 四态大势推演剧本 → 次日 09:45→收盘 表现")
    _summarize(lambda _, surp: surp, "2. 盘中 09:45 大势预期差 (实际盘口 - 昨日剧本) → 当日午后 & 次日表现")

    print(f"\n[3. 最近 {recent} 日逐日推演 → 次日 09:45 预期差 → 11:25 午盘换档 → 收盘核销]")
    for t_row, t1_row, fc, surp, reasons, diag in pairs[-recent:]:
        mid = classify_1125_midday_shift(surp, t1_row)
        mid_s = f" | 11:25:{mid}" if mid else ""
        print(
            f"  {t_row['trade_date']}→{t1_row['trade_date']} | 剧本:{fc['forecast_regime']:<16} "
            f"| 09:45:{surp:<13} | 极值:{t1_row['extreme_tag']:<16} | {diag}{mid_s}"
        )


def run_review(rows: list[dict[str, Any]], target_day: str, *, intraday: bool, midday: bool, seal: bool) -> None:
    idx = next((i for i, r in enumerate(rows) if r["trade_date"] == target_day), None)
    if idx is None:
        raise SystemExit(f"date {target_day} not found in merged history (latest={rows[-1]['trade_date']})")
    row = rows[idx]
    prev_row = rows[idx - 1] if idx > 0 else None
    sealed_map = load_sealed_forecasts()

    mode_lbl = "午盘11:25换档核销" if midday else ("盘中09:45实时对标" if intraday else "收盘复盘+推演明日")
    print("=" * 100)
    print(f"【COBRA 情绪推演与预期差核销 ({RULE_VERSION}) · {target_day}】 ({mode_lbl})")
    print("=" * 100)

    # Step 0: Verify prior forecast
    print("\n[STEP 0 · 昨日推演剧本核销 & 今日 09:45 预期差]")
    if prev_row is not None:
        prev_d = prev_row["trade_date"]
        prev_fc = sealed_map.get(prev_d) or predict_next_day(prev_row)
        src_lbl = f"已封存盲测剧本({prev_fc.get('rule_version','?')} @ {prev_fc.get('sealed_at','?')})" if prev_d in sealed_map else "因果重建昨日剧本"
        surp, reasons = classify_0945_surprise(prev_fc, row)
        print(f"  昨日({prev_d}) {src_lbl}: 【{prev_fc['forecast_regime']}】 — {prev_fc['base_script']}")
        print(
            f"  今日({target_day}) 09:45 实盘对照: Up45={_fmt(_f(row.get('up45')), '.1f', '%')} | "
            f"撤单={_fmt(_f(row.get('ylu_withdraw_rate')), '.1f', '%')} | 净Div45={_fmt(_f(row.get('clean_div45')), '+.2f')} | "
            f"昨跌停45={_fmt(_f(row.get('yld_45') if row.get('yld_45') is not None else row.get('old_ld_bleed_45')), '+.2f', '%')} | "
            f"热板45={_fmt(_f(row.get('hp_45_top5_net_yi')), '+.1f', '亿')} | 极值雷达={row['extreme_tag']}"
        )
        print(f"  => 09:45 大势预期差定性: 【{surp}】 ({'；'.join(reasons)})")
        mid_shift = classify_1125_midday_shift(surp, row)
        if mid_shift and (midday or not intraday):
            print(f"  => 11:25 午盘换档监测 : 【{mid_shift}】")
        if not intraday and not midday:
            print(f"  => 15:00 收盘核销     : {diagnose_eod_gap(prev_fc, surp, row)}")
    else:
        print("  (无前一日记录，跳过 Step 0)")

    # Step 6: Forecast T+1
    if not intraday and not midday:
        fc_next = predict_next_day(row)
        print(f"\n[STEP 6 · 推演下一交易日剧本 ({RULE_VERSION}, 严格仅用 <= {target_day} 数据)]")
        print(f"  明日大势周期定性: 【{fc_next['forecast_regime']}】")
        print(f"  基准推演剧本    : {fc_next['base_script']}")
        print(f"  正向超预期红线  : {fc_next['pos_surprise_rule']}")
        print(f"  负向不及预期红线: {fc_next['neg_surprise_rule']}")
        print(f"  建议仓位与节奏  : {fc_next['cap_hint']}")
        if seal:
            written = save_sealed_forecast(fc_next)
            if written:
                print(f"  [SEALED {RULE_VERSION}] 已正式封存 {target_day} → T+1 盲测剧本至 {DEDUCTION_LEDGER}")
            else:
                print(f"  [SEALED SKIP] {target_day} 已存在同版本 {RULE_VERSION} 封存记录，防篡改跳过覆盖")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", action="store_true", help="Run strict walk-forward backtest over archived history")
    ap.add_argument("--recent", type=int, default=14, help="Number of recent pairs to print in --backtest")
    ap.add_argument("--review", type=str, help="Run Step 0 verification + Step 6 next-day deduction for YYYY-MM-DD")
    ap.add_argument("--intraday", type=str, help="Run Step 0 09:45 live expectation-gap check for YYYY-MM-DD")
    ap.add_argument("--midday", type=str, help="Run 11:25 midday shift check for YYYY-MM-DD")
    ap.add_argument("--seal", action="store_true", help="Seal generated next-day forecast into blind ledger")
    args = ap.parse_args()

    rows = load_merged_history()
    if not rows:
        raise SystemExit("No evolution history found")

    if args.backtest:
        run_backtest(rows, args.recent)
    if args.review:
        run_review(rows, args.review, intraday=False, midday=False, seal=args.seal)
    if args.intraday:
        run_review(rows, args.intraday, intraday=True, midday=False, seal=False)
    if args.midday:
        run_review(rows, args.midday, intraday=False, midday=True, seal=False)
    if not (args.backtest or args.review or args.intraday or args.midday):
        run_review(rows, rows[-1]["trade_date"], intraday=False, midday=False, seal=args.seal)


if __name__ == "__main__":
    main()
