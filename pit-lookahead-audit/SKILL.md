---
name: pit-lookahead-audit
description: >-
  Audits quantitative trading backtests, factor studies, and strategy pipelines for lookahead bias,
  point-in-time (PIT) violations, overlapping-capital illusions, and execution traps.
  Use this skill whenever designing, reviewing, or validating any historical backtest, factor IC study,
  sector/theme mapping, or regime detector before trusting its numbers or promoting it to shadow/live trading.
---

# PIT & Lookahead Bias Audit Skill

Use this 7-point audit checklist to inspect every backtest, factor study, or strategy before accepting any performance claim. Every rule below was distilled from real bugs encountered in A-share quantitative research.

---

## The 7-Point Mandatory Audit Checklist

### 1. Static Label / Future Membership Leakage (`plate_members`, Names, ST, Industry)
- **Failure Mode**: Loading a single recent snapshot (e.g., today's `plate_members` or a static stock-name CSV) to classify historical dates. Retroactively relabelled winners inflate momentum/theme backtests dramatically (e.g., turning `-2%` into `+27%`).
- **Required Verification**:
  - Every `symbol → theme/sector`, `symbol → name`, and `ST/退` flag used on signal date `T` MUST come strictly from records with `effective_date < T`.
  - Assert in code: `all(updated_date is None or updated_date < T)` before generating signals for date `T`.
  - Never fall back silently to a stale static file (e.g., hardcoded `2026-10-29` `stock_static` missed 6 newly-ST stocks including 3 ChiNext `300` symbols!) or a newer snapshot without flagging `WARN`; in live trading always prefer TD `ReferenceSnapshotStore('stock_static')` `as_of` and verify its refresh cadence.

### 2. Simultaneous-Timestamp / Auction Fill Lookahead
- **Failure Mode**: Computing a signal from `09:25:00` auction data or `T open` breadth, and simulating a buy at that exact same `09:25:00` / `T open` price. Or filtering eligible themes (`>= 5` buyable members) using `T open` limit-ups BEFORE selecting `T-1` themes.
- **Required Verification**:
  - Signal timestamp MUST be strictly earlier than execution timestamp (`t_feature < t_fill`):
    - `T-1 15:00` signal → freeze universe & selection BEFORE inspecting `T open`; execute at `T open` (dropping only unbuyable limit-ups at execution).
    - `09:25:00` auction signal → earliest valid fill is `09:30:05 ask1` (never `09:25` open!).
    - `09:35:00` signal → fill at `09:35:05 ask1`; `09:45:00` stock + `<=09:45:40` plate signal → sell overnight positions strictly in an earlier sub-window (`09:44:00~09:45:05`, `ts_sell <= 09:45:05`) and fill new buys strictly in a later sub-window (`09:45:43~09:45:59`, `ts_buy >= 09:45:43`), asserting event-sorted `INTRADAY CASH NEGATIVE EVENTS == 0` (sharing the same `09:45:43..59` window for both sell and buy causes millisecond buy-before-sell inversions, `C1756→C1757`).

### 3. Overlapping-Capital Compounding Illusion (`T+1` Holding Lock-Up)
- **Failure Mode**: Compounding 100% of capital every single day on a `T open → T+1 15:00 close` return series. Under A-share `T+1` rules, `T open → T+1 close` locks capital for **2 full sessions**, so a single account cannot reinvest 100% on `T+1 open`!
- **Required Verification**:
  - Any `T → T+1 Close` backtest MUST report a **real 2-tranche (50%/50% alternating capital) account NAV** alongside paper daily compounding.
  - Only strictly non-overlapping horizons (`T open → T+1 open`, or `T 09:45 → T+1 09:45` sync-switch) may compound 100% capital daily in a single account.

### 4. Execution & Liquidity Reality (Limit-Up, Limit-Down, Missing Quotes)
- **Failure Mode**: Buying one-word limit-ups (`ask1 == 0` or `open_pct >= 9.8% / 19.8%`), selling locked limit-downs (`bid1 == 0`), or silently treating missing exit quotes as `0%` return.
- **Required Verification**:
  - Entry requires positive displayed ask price & volume (`ap1 > 0 and av1 > 0`) on tick data, or `open_pct < 9.8%` (Main) / `< 19.8%` (ChiNext) on daily bars.
  - Exit requires positive bid price & volume (`bp1 > 0 and bv1 > 0`) on tick data.
  - Report exact quote coverage (`valid / total`). Never silently zero-fill missing exits.
  - Deduct explicit round-trip friction (at least `20 bps`: `10 bps` per side).

### 5. Universe Completeness, Unseasoned IPO Pollution & Survivorship Bias
- **Failure Mode**: Computing market-wide regime indicators (index, MA20 breadth, limit-down count, `div45 = top50_45 - med45`) on a biased subset, letting first-5-day unlimited-band IPOs (`N/C` stocks, `+200%~+400%`) pollute Top-N cross-sectional means (`5/7` raw `div45>=3.5` triggers in 42d were single-IPO artifacts, `C1764`), or joining an auxiliary table that silently lacks an entire board (e.g., `STAR 688 = 0%` non-null in `C1717`, causing backtest-vs-live stock pool drift in `C1762`).
- **Required Verification**:
  - Report exact daily stock count denominator (`min ~ max` stocks/day) and **per-board (`MB / CYB / STAR / BJ`) non-null coverage** for every joined feature.
  - Exclude unseasoned stocks (`< 5` prior daily bars in trailing 90d or `N/C` prefix) from cross-sectional means, theme capacity reservoirs, and candidate pools, and audit every triggered market brake day-by-day.
  - Verify whether delisted/suspended stocks are present in the bar source; explicitly flag if the database only retains currently active symbols.

### 6. In-Sample Normalization & Multiple-Testing Leakage
- **Failure Mode**: Using full-sample means/stds/percentiles to normalize factors or compute sentiment temperature, or scanning hundreds of factor pairs on a short window (`< 60` days) and cherry-picking the top survivor.
- **Required Verification**:
  - Every rolling percentile, z-score, rank, or regime threshold MUST use strictly causal history (`<= T-1` or `<= checkpoint`).
  - Report: total hypotheses/pairs tested, chronological split-half consistency (First Half vs Second Half), `Ex-Best-Day` return, and neighbor smoothness (`Top3 ≥ Top5 ≥ Q5`).

### 7. Retrospective Archive & Mutable-DB Honesty
- **Failure Mode**: Assuming that sorting a retrospective API archive (e.g., Kaipan `his_bans`/`his_zha`) or mutable database (`daily_kline_v1`) by `trade_date` proves historical publication time or zero post-hoc revisions.
- **Required Verification**:
  - Explicitly distinguish **Event-Time Ordered Retrospective Backtest** (no known code-level lookahead) from **Forward Shadow Live Evidence** (frozen real-time logs).
  - Verify **Live-vs-Backtest Feed & Replay Parity**: e.g., post-hoc `kaipanla_fenbi2` includes every stock's `09:25` opening match whereas live `stock_tick_v2` drops 10%–15% of `09:25:00+` final ticks unless virtual-match fallback (`09:24:30–09:24:59`) is applied; for post-09:30 intraday open returns use continuous tick `o_milli / pc_milli - 1` rather than `09:24` pre-match proxies (`p90` error `2.81%`). Before production merge, run `load_live_shadow_snapshot(..., extra_needs=...)` across `>=4` historical dates spanning disk/TD/Redis + trigger/brake days to assert **100% symbol-and-order parity** with the research ledger (`C1763`), followed by a **Day-1 live post-run forensic audit** (`C1764`).
  - Never promote a strategy to real money solely on retrospective backtests without forward shadow verification.

---

## Required Audit Output Format

Whenever this skill is invoked, conclude the review with a concise **PIT Audit Scorecard**:

```markdown
| # | Check | Status (`PASS / WARN / FAIL`) | Concrete Evidence / Impact |
| --- | --- | --- | --- |
| 1 | Static Label / Future Membership | ... | ... |
| 2 | Simultaneous Fill / Cutoff Order | ... | ... |
| 3 | Non-Overlapping Capital Accounting | ... | ... |
| 4 | Limit-Up/Down & Missing Exit Handling | ... | ... |
| 5 | Market Universe & Survivorship | ... | ... |
| 6 | Causal Normalization & Multiple Testing | ... | ... |
| 7 | Retrospective Archive vs Live Proof | ... | ... |
```

If ANY check is `FAIL`, the backtest headline number MUST be rejected and re-run after fixing the leak. If checks are `WARN` (e.g., retrospective Kaipan archive or paper overlapping index), state the exact real-account adjusted number and caveat upfront.
