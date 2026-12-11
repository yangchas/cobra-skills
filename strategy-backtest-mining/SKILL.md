---
name: strategy-backtest-mining
description: Standard operating procedure and reusable ledger templates for A-share opening and auction strategy backtest mining, including universe slicing, Top-K truncation, exit clocks, non-overlapping capital sleeves, friction stress, parameter plateaus, and cross-pillar correlation.
---

# Strategy backtest mining

Use for discrete A-share opening/auction rules, filters and portfolio backtests. The research trio is:

- [opening-auction-factor-mining](/home/exedev/repos/.agents/skills/opening-auction-factor-mining/SKILL.md): continuous factor IC, IR, deciles and five-pillar conditional beta.
- **strategy-backtest-mining**: discrete rules, Top-K selection and actual account NAV/MDD.
- [pit-lookahead-audit](/home/exedev/repos/.agents/skills/pit-lookahead-audit/SKILL.md): mandatory seven-point scorecard for both; read and apply it on every study.
- [cobra-data-scheduler-atlas](/home/exedev/repos/.agents/skills/cobra-data-scheduler-atlas/SKILL.md): verified TDengine multi-factor horizon (**hard rule: complete multi-factor data starts `2026-10-09` on `stock_tick_v2` + `auction_snapshot_v2` and `2026-10-29` on multi-timepoint `hot_plates`; `< 2026-10-09` `kaipanla_fenbi2` is bare trade prints ONLY — never propose >40d multi-factor backtests or passive 80–100d waiting**), field units, and live `09:25` fallback rules.

Research sources are read-only. Do not write TDengine, Redis, production code or services without separate authorization. Freeze input versions, effective and availability times, historical universe, signal/entry/exit clocks, ranking, tie-breaking, fill convention, cost and missing policy; preserve dated evidence and hashes. Retrospective event time is not proof of historical availability or forward execution. Missing is not zero.

**Distribution-First Threshold Rule:** Before testing any discrete filter threshold (such as `flips <= X` or `vol_accel > Y`), inspect and report the target pool's empirical p10/p25/p50/p75/p90, valid/missing counts and resulting pass/fill counts. Diagnose 0-fill and 100% pass-through filters; do not treat either as informative. Distribution exploration is itself research: record variants and avoid using full-sample quantiles as a supposedly causal live threshold. Freeze thresholds using prior data or a predeclared causal rule and evaluate out of sample.

## Four axes

1. **Universe and regime.** Slice main board `00/60` and ChiNext `300/301` (explicitly state whether STAR `688` contributes to market/theme capacity reservoirs while tradable candidates remain `00/60/30`), Relay and Strict Non-Relay, and `BULL`, `BEAR`, `BEAR_ICE <= 25°`. **Mandatory 5-Day `N/C` Unseasoned IPO Filter (`C1764/C1766`)**: exclude newly listed stocks with `< 5` prior daily bars in trailing 90 calendar days or `N/C` name prefix from all cross-sectional Top-N means (e.g., `div45`), theme capacity sums, and candidate pools, and print day-by-day attribution for every triggered market brake. **Per-Board Coverage Audit (`C1762`)**: when joining any auxiliary feature table, print non-null coverage separately for `MB / CYB / STAR / BJ` so a board-truncated table (`STAR = 0%`) never silently shrinks the backtest universe. Preserve real-time pagination misses (`<=1%`) as honest `NaN` rather than zero-filling; for post-09:30 intraday open returns use continuous tick `o_milli / pc_milli - 1` rather than `09:24` pre-match proxies.
2. **Top-K and ranking.** Test Top 3, Top 5 and All on each relevant pool. Freeze rank direction, deterministic tie-breaks and any selection filters using only information available `<= t_signal`, strictly before fill. Examples: `amt25` descending, `pos20_prev` ascending, `ret1_prev` ascending, factor score descending. Measure retention, fill counts, selected names and valid exits. Fill-time quotes can constrain execution but cannot select or rank.
3. **Exit clock and capital.** For a verified `T+1 09:31:30` sell followed by `T+1 09:32:05` buy, or a verified `09:45` sync-switch with physical sub-window separation (**`ts_sell <= 09:45:05` (`quotes_094500`) < `t_signal <= 09:45:40` < `ts_buy >= 09:45:43` (`quotes_094545`)** — never take both sell and buy `LAST_ROW` inside the same `09:45:43..59` window, and assert timestamp-sorted **`INTRADAY CASH NEGATIVE EVENTS == 0`**), use 100% single-account non-overlapping compounding (and test deduplicated `UNION` with single-stock cap `min(1/3, 1/m)` against fixed `50%/50%` sleeves when merging sub-modes). For `T 09:30:05` or `09:32:05` buy to `T+1 09:45` bid1 sell, or `T+1 close` mark, use alternating 50%/50% sleeves: the exit occurs after the next morning's entry. Keep cash idle on 0-fill days; any missing held exit invalidates account NAV and MDD to NA, never zero. A close mark is not an executable exit; label it and evaluate execution separately. Check actual trading calendar, release order, quote freshness, positive bid/ask and displayed sizes; quoted depth does not guarantee execution. Model portfolios and weights explicitly; do not substitute mean trade returns for account returns.
4. **Robustness and fit.** Test a predeclared ±20% neighbor grid for each numerical parameter and reject isolated spikes; report sample counts and all results. Stress 20/40/60/80 bps round-trip and report entry/exit top-of-book yuan notional median and p10 after validating price and volume units. Compare chronological first/second halves and account return excluding the best settled day. Report active-day overlap and daily settled account-return correlation with the **active live pillars** (`b1_dual_green`, `c6_300_ice_pos20_top5`, `dt_s3_seat_follow`, and unified portfolio `unified_ab50_dtcool0`), including date alignment, shared observations, idle-day convention and insufficient/constant-series NA. Correlation is descriptive, not proof of diversification. Append every trial, including failed and discarded variants, to local `experiments.jsonl`: unique ID, timestamp, hypothesis, parameter grid, pool, period, clocks, cost, sample counts, results or null, status, source/code hashes and reason. Preserve records and snapshot hash. For Bailey DSR, report total recorded research-family trials, justified effective independent trial count and sensitivity, return frequency, moments, sample length, null benchmark and serial-dependence limitations; do not claim significance from an exploratory short sample.

## Reusable NumPy ledger templates

The input is one element **per consecutive trading session**, ordered by entry date. `None` means no filled position (idle cash); a finite decimal is the equal-weighted, fully invested sleeve return after all desired costs, settled next trading session; `np.nan` means at least one held exit is missing. Construct daily portfolio returns from actual filled weights and exits upstream; missing constituent exits must propagate to `np.nan`. A zero return is a real flat trade, not no-fill. No partial fills, leverage, intraday marks, varying holding periods or delayed exits are modeled. Validate those separately. Input returns below -100% and infinities are rejected. Each sleeve compounds its own equity; the reported MDD uses initial NAV and settlement NAV only, not intraday drawdown. Final open positions are settled in an extra terminal step. For the sync-switch model, each prior exit must actually settle before that day's entry. For the sleeve model, the prior position settles after that day's entry, so alternate sleeves and require at least two.

```python
import numpy as np


def _daily_values(daily_returns):
    values = []
    for value in daily_returns:
        if value is None:
            values.append(None)
            continue
        x = float(value)
        if np.isinf(x) or x < -1:
            raise ValueError("returns must be >= -1, finite, or NaN for missing exit")
        values.append(x)
    return values


def _metrics(nav):
    nav = np.asarray(nav, dtype=float)
    peaks = np.maximum.accumulate(nav)
    # An account already at zero remains at zero; its drawdown is 100%.
    drawdowns = np.divide(nav, peaks, out=np.ones_like(nav), where=peaks > 0) - 1
    return (float((nav[-1] - 1) * 100), float(drawdowns.min() * 100))


def run_sleeve_account(daily_returns, n_sleeves=2):
    """Alternating equal-capital sleeves; returns cumulative return and MDD in %."""
    if isinstance(n_sleeves, bool) or not isinstance(n_sleeves, (int, np.integer)) or n_sleeves < 2:
        raise ValueError("n_sleeves must be an integer >= 2")
    values = _daily_values(daily_returns)
    if any(x is not None and np.isnan(x) for x in values):
        return (np.nan, np.nan)
    equity = np.full(n_sleeves, 1.0 / n_sleeves)
    nav = [1.0]
    pending = None
    for i, value in enumerate(values):
        # Today's entry uses a different sleeve from the position settling today.
        if pending is not None:
            sleeve, ret = pending
            equity[sleeve] *= 1 + ret
            nav.append(float(equity.sum()))
        pending = None if value is None else (i % n_sleeves, value)
    if pending is not None:
        sleeve, ret = pending
        equity[sleeve] *= 1 + ret
        nav.append(float(equity.sum()))
    return _metrics(nav)


def run_sync_switch_account(daily_returns):
    """100% account, with every exit before the next entry; results in %."""
    values = _daily_values(daily_returns)
    if any(x is not None and np.isnan(x) for x in values):
        return (np.nan, np.nan)
    nav = [1.0]
    for value in values:
        if value is not None:
            nav.append(nav[-1] * (1 + value))
    return _metrics(nav)


def ex_best_1d(daily_returns, account=run_sleeve_account):
    """Remove the best settled account P&L day and rerun; return (return%, MDD%).

    Replace its trade return with 0, preserving the sleeve schedule and all other
    signals. Choose best by absolute account NAV gain, not trade return. For the
    supplied templates each entry has its own next-session settlement.
    """
    values = _daily_values(daily_returns)
    baseline = account(values)
    if np.isnan(baseline[0]):
        return (np.nan, np.nan)
    filled = [i for i, value in enumerate(values) if value is not None]
    if not filled:
        return baseline
    # Prefix return differences equal settled account P&L for each position.
    gains = []
    previous = 0.0
    for i, value in enumerate(values):
        current = account(values[:i + 1])[0]
        if value is not None:
            gains.append((current - previous, i))
        previous = current
    best = max(gains, key=lambda pair: pair[0])[1]
    values[best] = 0.0
    return account(values)


def friction_stress_table(raw_trade_returns, bps_list=(20, 40, 60, 80)):
    """Subtract round-trip bps additively; return {bps: net decimal ndarray}.

    Raw returns must be gross, before costs. NaN remains NaN. This approximation
    is not a replacement for side-specific price/fee modeling; aggregate each
    scenario into daily portfolios and run the appropriate account ledger.
    """
    raw = np.asarray(raw_trade_returns, dtype=float)
    if np.isinf(raw).any() or (raw < -1).any():
        raise ValueError("raw returns must be >= -1, finite, or NaN")
    result = {}
    for bps in bps_list:
        bps = float(bps)
        if not np.isfinite(bps) or bps < 0:
            raise ValueError("bps must be finite and nonnegative")
        result[bps] = raw - bps / 10000.0
    return result
```

Ex-best-day is a sensitivity scenario, not a revised live history. Report its selection and treatment; for multiple settlements per day first aggregate their realized account P&L by actual settlement date. If costs push a modeled return below -100%, the simple ledger rejects it; use an explicit execution/fee model rather than silently clipping.

## Mandatory report and PIT audit

Print trade-level and real-account results side-by-side for each variant and cost scenario; do not substitute paper compounding for deployable capital accounting. Include entry and exit clocks, pool and regime, Top-K/rank, period, trade/active/idle counts, quote coverage and missing held exits. For example:

| Variant / cost | Trades / active / idle | Trade mean / median / win % | Account model | Account cumulative % | Settlement MDD % | Ex-Best-1-Day % | First / second half % | Capacity median / p10 yuan |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ... | ... | ... | ... | ... | ... | ... | ... | ... |

Include threshold quantiles and pass rates, full plateau and friction ladder, and cross-pillar overlap/correlation. For split halves specify boundary, capital initialization and treatment of positions crossing it; do not discard an unresolved held exit. Explain divergences such as positive mean trade return with negative real sleeve NAV.

Print all seven rows below with `PASS`, `WARN` or `FAIL`, concrete evidence, denominators and account impact; follow the linked audit's detailed checks. Any FAIL rejects the headline pending correction and rerun. For WARN give the adjusted account result or NA and the limitation.

| # | PIT audit check | Status | Evidence / impact |
| --- | --- | --- | --- |
| 1 | Static labels and future membership | ... | ... |
| 2 | Signal cutoff and fill ordering | ... | ... |
| 3 | Non-overlapping capital accounting | ... | ... |
| 4 | Executable quotes, friction and missing exits | ... | ... |
| 5 | Universe completeness and survivorship | ... | ... |
| 6 | Causal normalization and multiple testing | ... | ... |
| 7 | Retrospective archive versus forward proof | ... | ... |
