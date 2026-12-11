---
name: opening-auction-factor-mining
description: Comprehensive SOP for mining, validating, and productionizing A-share opening auction (09:15-09:25) and continuous opening (09:30-09:32) alpha factors under Cobra's data realities.
---

# Opening and auction factor mining

Use for Cobra A-share opening factor research and shadow preparation. Read `/home/exedev/repos/.agents/skills/pit-lookahead-audit/SKILL.md` and produce its seven-row scorecard. Use `/home/exedev/services/engine-next/shared/venv/bin/python`. Research is read-only against TDengine and production Redis; never modify production strategy, pipeline, handlers or live services without separate authorization. Archive outputs in the card-designated output directory (defaulting to dated `/home/exedev/validation/` if unspecified), with hashes and a concise evidence index. Distinguish event-time retrospective evidence from forward availability and production execution. **Execution policy:** Do not halt at preflight over known retrospective caveats or standard unit conversions; disclose them transparently as `WARN` in the PIT scorecard and complete the full 28-day computation. Only abort on hard schema errors or unresolvable lookahead leaks.

## Data and definitions

Query live database date spans before every study (see [cobra-data-scheduler-atlas](/home/exedev/repos/.agents/skills/cobra-data-scheduler-atlas/references/data-assets-and-third-party.md) for the authoritative TDengine catalog):
- **Daily baseline**: `core_data.daily_kline_v1` (`2026-05-12 ~ live`), `core_data.daily_dde_v1` (`2025-06-27 ~ live`), `core_data.chip_indicators_v1`, `core_data.price_volume_indicators_v1`.
- **Multi-factor horizon iron law (`<= ~40d`, `2026-10-09+`)**: **Window A** `market_data1.stock_tick_v2` + `market_data1.auction_snapshot_v2` (`2026-10-09 ~ live`, 3s L1 5-level snapshots written until `09:45:59` daily + `09:20/09:24/09:25` auction slices) and continuous multi-timepoint `hot_plates` (`2026-10-29 ~ live`) define the ONLY complete multi-factor window. Older `stock_tick_history_2026.kaipanla_fenbi2` (`2026-01-05 ~ 2026-09-29`) has bare trade prints ONLY (zero L1 orderbook, zero `09:20/09:24` withdrawals, zero multi-timepoint plate flows, zero PIT `plate_members` snapshots) — never propose >40d multi-factor backtests or 80–100d passive waiting!
- **Verified TDengine `stock_tick_v2` field units & `09:25` fallback**: `px_milli`, `pc_milli`, `ap*_milli`, `bp*_milli` are milli-yuan (`÷ 1000` for yuan); `amt_yuan` is yuan; `vol_units`, `bv*`, `av*` are **lots (100 shares)** (empirically verified: `delta_amt / delta_vol / px` median `99.87` across 5,095 stocks, so `vwap_yuan = delta_amt / (delta_vol * 100)`). Note that ~10%–15% of live stocks lack a `09:25:00+` final tick in `stock_tick_v2`; `TDReader.read_ticks` automatically falls back to `09:24:30–09:24:59` virtual match (`bp1 == ap1 > 0`, `amt_yuan = min(px*bv1, px*av1)*100//1000`, matching C++ `tickd` `auction_snapshot_v2.match_amt_yuan` 100%). Always verify actual coverage and universe each run. L1 has prices, pre-close, matched amount, and five levels of displayed bid/ask prices and volumes. It does **not** have individual order or cancellation events. Do not call inferred queue changes cancellations, commitment, or true order flow. A retrospective partition's trade date or latest modification time does not prove its historical availability; mark unknown provenance WARN.

For each symbol let `P20`, `P24`, `P25` be the last valid observed L1 prices by 09:20:00, 09:24:58, 09:25:00, with timestamps and bounded staleness reported, and `C` previous close. Let `V20,V24` be displayed `bv1`, not matched volume; validate its auction semantics before interpretation. Missing, nonpositive denominators, invalid prices, or insufficient observations produce missing, never zero. Define:

1. Auction trajectory: `auc_drift_24_20=(P24-P20)/C`, `auc_drift_25_24=(P25-P24)/C`, `auc_vol_accel=V24/V20` for positive V20, `auc_late_surge=1[P24>P20 and P25>=P24]`, `auc_fade_trap=1[P20>P24 and P25<P20]`. These are L1 proxies, not direct evidence of order cancellations or matched-volume acceleration.
2. Opening persistence: for valid quote i, `O_i=(bv1_i-av1_i)/(bv1_i+av1_i)` with nonnegative sizes, positive sum, valid positive uncrossed prices. `single_obi_32` is latest valid O at or before 09:32 within a predeclared freshness bound. `tw_obi_32=sum(O_i*dt_i)/sum(dt_i)` using forward-held intervals clipped to [09:30,09:32], with coverage and maximum gap thresholds; equal snapshot means are not time-weighted on irregular data. `obi_pos_ratio_32=sum(1[O_i>0]*dt_i)/sum(dt_i)`; `obi_flips_32` counts adjacent strict positive-to-negative or negative-to-positive transitions (declare zero handling). For adjacent valid quotes, `db=bv_i` if bid price rises, `bv_i-bv_prev` if equal, else `-bv_prev`; `da=av_i` if ask price falls, `av_i-av_prev` if equal, else `-av_prev`; `snap_ofi_32=sum(db-da)/sum(bv_i+av_i)` for transitions, positive denominator. This is a snapshot proxy for Cont OFI, not event-level OFI. `ret_32_30=(P32-P30)/C`; `p32_ge_p25=1[P32>=P25]`. Document coverage, sampling and endpoints.
3. Theme leave-one-out: freeze each `M_T` using records effective and available before T; exclude target i. With `r_j,t=P_j,t/C_j-1`, `theme_loo_ret32=mean(r_j,32)` across valid other members; `theme_loo_up_chg32=mean(1[r_j,32>0])-mean(1[r_j,25>0])` on the **same paired valid members**; `theme_loo_hold_ratio32=mean(1[P_j,32>=P_j,25])` on that paired set. Require at least two other valid members; report denominator and coverage. Disclose overlap or theme-selection policy.
4. Liquidity/risk: `spread_bp_25=10000*(ask25-bid25)/((ask25+bid25)/2)` for positive uncrossed quotes; if substituting another checkpoint, name and report it separately. `dist_limit_down=(P25-L_T)/P25` using the actual PIT lower limit `L_T` including ST, board, listing and rounding rules; an assumed 10%/20% band is an unverified approximation. `entry_depth_yuan=ask_fill_yuan*ask_size_fill` only after verifying size units. Entry depth observed at 09:32:05 is an execution constraint/diagnostic, **not** a 09:32 signal or factor; use a separately named pre-cutoff depth as a candidate. A quoted depth does not guarantee execution or future exitability.

## Five-stage lifecycle

1. **Construct panel.** Freeze universe, names/ST, themes and T-1 daily inputs using their effective and availability timestamps. Retain timestamp and source/version for every observation. Require `t_feature <= T 09:32:00 < t_fill = T 09:32:05`; never use fill-time data for selection, ranking or factor evaluation. Define checkpoint freshness and missingness before inspection. Use positive ask price and volume at the fill timestamp; use positive next-session bid price and volume at the specified exit timestamp. If exact ticks are absent, disclose and validate a prespecified executable quote convention; do not label a stale last quote as exact. Record counts at every join and rejection.
2. **Clean and compare.** Inspect missingness, units, stale/crossed quotes, duplicates, denominators and distributions by date. Clip outliers using thresholds learned from strictly prior history or predeclared same-checkpoint cross-sectional rules; apply `log1p` to nonnegative amount and depth where appropriate. Do not impute unavailable exits or silently replace missing factors with zero. Compare against PIT price-volume baseline (`pos20_prev`, `log1p(amt25)`, `p25`) and historical distributions; disclose all changes and retention.
3. **Incremental validation.** Predeclare eligible universe and outcome; compute daily cross-sectional Spearman Rank IC and IC mean / sample standard deviation (IR), number of days and coverage. Report all D1–D10 daily equal-weighted decile returns, ties and D10–D1, including monotonicity, not just endpoints. Regress each candidate against the baseline with an intercept and standardized/ranked inputs within each day; report coefficients, regularization, units, daily sample counts, uncertainty and factor correlations, and distinguish conditional association from causal orthogonality. Exclude invalid exits from descriptive IC only while reporting missingness and selection bias. Model actual account NAV with two alternating 50% capital sleeves for T entry and T+1 09:45 exit, including idle cash and at least 10 bp per side. Each sleeve may be reinvested only after cash is released; unresolved exits make NAV unknown until explicitly modeled, never 0% return. Quote size, participation, fees and slippage constrain realism.
4. **Stress and multiple testing.** Freeze hypothesis inventory, thresholds, variants and number of trials, including discarded experiments. Report chronological first/second half, ex-best-day account performance, neighboring-threshold smoothness and coverage. Compute deflated Sharpe ratio with an explicitly documented return frequency, sample length, skewness, kurtosis, effective independent trial count and selection benchmark; report assumptions and sensitivity to correlated trials. For nonannualized per-period observed Sharpe `SR`, benchmark `SR0`, `n` returns, skew `g3` and ordinary kurtosis `g4`, use `DSR = Phi((SR-SR0)*sqrt(n-1)/sqrt(1-g3*SR+(g4-1)*SR**2/4))`; obtain `SR0` as the expected maximum Sharpe under the documented multiple-trial null, accounting for dependence and sensitivity to the effective trial count. State serial-dependence limitations and do not mix annualized Sharpe with per-period moments. The 28-session sample is exploratory and insufficient to establish robust significance; DSR is not a substitute for out-of-sample or forward validation. Avoid post-selection claims based on an uncorrected t-statistic.
5. **Shadow promotion.** Freeze formula, source/version and timestamps, universe, thresholds, missing policy, costs, configuration and code hash before the forward period. Put any authorized implementation behind an external, default-off config toggle. Capture timestamped inputs and daily candidate/coverage, divergence, rejection, quote and simulated execution summaries. Review audit and forward evidence before any promotion; production mutation requires explicit authorization and separate controls.

## Experiment registry and daily baseline

Append every trial, including discarded variants, to a local `experiments.jsonl` ledger before drawing conclusions. Each JSON object must include `date` (ISO date), `candidate_id` (unique trial/variant ID), `formula`, `universe`, `n_obs`, `rank_ic`, `d10_d1`, and `status` (for example `completed`, `discarded`, or `failed`). Record unavailable statistics as JSON null, never zero; preserve existing records and identify outcome, units, sample period, and changes in additional fields. Include all related trials in the ledger, even failed and abandoned ones. Record the ledger path and snapshot hash in the study evidence.

For Bailey's DSR null benchmark `SR0`, explicitly use `N_trials`, the total count of recorded trials in the relevant research family, as the nominal trial count. Estimate the expected maximum Sharpe under the multiple-trial null with this input and document the null dispersion and return frequency. Since variants are correlated, also report sensitivity using a justified effective independent count between 1 and `N_trials`; do not silently replace the recorded total with that estimate.

Integrate the 115-session daily baseline using five PIT pillars: `pos20_prev` (T-1 20-session price position), `amt_5d` (five-session amount through T-1), `amp5` (five-session amplitude through T-1), `cap_yi` (PIT float capitalization in 100 million yuan), and `dde1_pct_prev` (T-1 net main-force DDE divided by T-1 amount). Verify coverage, source availability, units and transformations, and retain missing values. On the overlapping 28-day tick panel, run daily cross-sectional partial regressions of the outcome on all five pillars plus each candidate, with an intercept and predeclared ranked or standardized inputs; report per-day coverage, coefficient, uncertainty and correlation. A candidate oriented so higher values predict higher returns must have positive partial beta over all five pillars before promotion; direction must be frozen before evaluation. Positive beta alone does not establish significance or causality.

## Three-tier gating funnel

| Tier | Evidence required | Decision |
| --- | --- | --- |
| Tier 1: 探索通过线 (Exploratory Filter) | PIT scorecard without FAIL; recorded trials, coverage, rank IC, deciles, costs, split-half and positive partial beta over all five daily pillars. | Retain as exploratory; 28 days alone cannot establish robustness. |
| Tier 2: 影子冻结线 (Shadow Freeze Line) | Tier 1 plus frozen formula, direction, sources, universe, missing policy, costs, code hash and prospective shadow plan; multiple-testing and DSR assumptions documented. | Begin authorized forward shadow observation; no live order authority. |
| Tier 3: 实盘准入线 (Live Production Gate) | Tier 2 plus reviewed forward evidence, execution and capacity checks, operational controls and explicit production authorization. | Consider a separately authorized live rollout; unmet evidence blocks promotion. |

## PIT audit scorecard

Include all seven rows from the PIT skill: (1) static labels/theme membership, (2) feature/fill ordering, (3) account overlap, (4) executable quotes, friction and missing exits, (5) universe/survivorship, (6) normalization and multiple testing, (7) retrospective archive versus forward proof. Give PASS/WARN/FAIL with actual evidence and impact, denominators and account result. Any FAIL rejects the headline and requires a corrected rerun. WARN must state the adjusted account result or NA and its limitation. Event time alone does not establish publication time.

## Templates

For discrete strategy/rule backtests, use [strategy-backtest-mining](/home/exedev/repos/.agents/skills/strategy-backtest-mining/SKILL.md).
It provides reusable non-overlapping sleeve ledger templates and account-level validation.

Read-only extraction, with explicit timestamps (validate date inputs and read credentials before use):

```python
from datetime import date
import taos

def opening_ticks(day, config):
    d = date.fromisoformat(day).isoformat()
    conn = taos.connect(config=config)
    try:
        cur = conn.cursor()
        try:
            cur.execute(f"SELECT ts,symbol,px_milli,bp1_milli,bv1,ap1_milli,av1,amt_yuan "
                        f"FROM market_data1.stock_tick_v2 WHERE ts >= '{d} 09:30:00' "
                        f"AND ts <= '{d} 09:32:00' ORDER BY symbol,ts ASC")
            names = [c[0] for c in cur.description]
            return [dict(zip(names, row)) for row in cur.fetchall()]
        finally:
            cur.close()
    finally:
        conn.close()
```

Evaluation skeleton: rank using only signal-time inputs, then attach execution and outcome; missing exits remain missing. Implement the sleeve ledger and full decile/uncertainty diagnostics separately with tested timestamp and cash-release semantics.

```python
import numpy as np

def daily_ic(frame, factor):
    x = frame[[factor, 'net_return']].replace([np.inf, -np.inf], np.nan).dropna()
    if len(x) < 20 or x[factor].nunique() < 2 or x.net_return.nunique() < 2:
        return np.nan
    return x[factor].rank().corr(x.net_return.rank())

# Features and selection must have been frozen at or before 09:32:00.
# fill_ask and exit_bid must be positive, with positive sizes and valid timestamps.
net_return = exit_bid * 0.999 / (fill_ask * 1.001) - 1
```
