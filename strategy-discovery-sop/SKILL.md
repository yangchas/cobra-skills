---
name: strategy-discovery-sop
description: End-to-end 6-stage SOP for discovering, narrowing, factor-mining, validating, and promoting A-share quantitative trading strategies from raw trading intuition to Shadow production, distilled from the Phase 37 symbiotic-resonance discovery.
---

# Strategy Discovery SOP (从交易直觉到影子策略的 6 阶段标准挖掘流程)

Use this skill whenever starting from a **raw trading idea / market observation** (e.g., leader-follower symbiosis, board-relay resonance, auction anomaly) and turning it into a validated, PIT-clean strategy.

This skill orchestrates the full discovery lifecycle and delegates specialized checks to:
- `cobra-system-playbook` — owner working cadence, dispatch boundaries, and critique discipline
- `cobra-data-scheduler-atlas` — verified TDengine/Redis tables, tick windows, and live schedule facts
- [falsified-graveyard.md](./references/falsified-graveyard.md) — **mandatory pre-check**: already-falsified strategies, factors, and position-sizing methods (never re-mine dead ideas!)
- `pit-lookahead-audit` — mandatory 7-point PIT scorecard on every study
- `opening-auction-factor-mining` — factor IC/IR, TDengine units, and 3-tier gating
- `strategy-backtest-mining` — non-overlapping capital sleeves, friction stress, and `Ex-Best-1D`

---

## Core Principle: Narrow the Phenomenon First, Mine Factors Second

> **Never tune parameters on a losing broad hypothesis.**
> When a raw idea loses money across the broad universe (e.g., Phase 37A–37C broad symbiotic arbitrage lost `-9.6%` to `-35.6%`), do NOT curve-fit thresholds on a 28-day tick window. Instead, **zoom out to the full daily ladder (120+ days)**, dissect the exact **winner morphology**, narrow the **structural phenomenon itself**, and only then mine PIT-clean factors.

---

## Top-Down & Bottom-Up Mining Paradigm (自顶向下与自底向上双闭环)

When mining from macro/sector dynamics (complementing Stages 0–5 below):
1. **Top-Down: Macro/Sentiment Regime → Profitable Sectors (自顶向下定战场与板块)**
   - Slice trading days strictly using **pre-cutoff** regime states (`B1` BULL/BEAR, EOD temperature `<=25°` / `25~45°` / `>=45°`, `T-1` `WeatherSoloRegime` `WARM/COLD_SOLO` vs `CROWDED`).
   - Identify sectors using TDengine `ReferenceSnapshotStore` (`plate_registry` + multi-membership `plate_members`), **anchoring recent 20d limit-up leaders strictly to their historical `limit_up_detail_v1` themes** so cross-theme leaders cannot hijack small plates (`C1642`).
   - Screen sectors by `09:25` 5-day auction surge (`crowding_multiple`), positive auction breadth/mean return, and verify positive sector `Ex-Best-1D` before mining individual stocks.
2. **Bottom-Up: Buyable Big-Winners → Generalizable Timeline Factors (自底向上从可买大肉股挖因子)**
   - Enforce **strict buyability first**: exclude ST/退 and `key_monitoring_period_v1`, and require `ap1_milli > 0 and av1 > 0` at every entry clock (`09:30 / 09:32 / 09:35 / 09:45`) and `bp1_milli > 0 and bv1 > 0` at exit.
   - Dissect `big winners (>=+5%)` vs `big losers (<=-3%)` jointly along the `09:25 -> 09:30 -> 09:32 -> 09:35 -> 09:45` timeline across **4 generalizable factor families** (morphology/pattern, technical/chip, DDE/volume flow, 5-level orderbook/lift-accel), keeping only factors with consistent split-half IC direction.
   - **Occam's Razor `Top-K` Gate (`C1636`)**: Always benchmark composite factor scores against the simplest baseline (e.g., pure `lift_leaders` `Top-2`/`Top-3`) under non-overlapping capital or `sell_on_new_signal` (`20/40bps` + `Ex-Best-1D`); discard complex models that fail to beat the simple baseline.

---

## The 6-Stage Discovery Workflow

### Stage 0 — Hypothesis Framing & Timeline Anchoring (假设拆解与时间轴锚定)
Before writing any SQL/Python, explicitly declare the **Strategy Archetype** and its exact decision/execution timeline so zero lookahead can sneak in:
- **Archetype A — Relay / Resonance (连板/共振接力)**: `T` 15:00 EOD formation → `T+1` 09:25 auction confirmation + `09:30:05` entry → `T+2` `09:31:30` exit.
- **Archetype B — Regime / Mean-Reversion (冰点超跌/反转, e.g. `C6`)**: `T-1` 15:00 macro regime + `pos20` screen → `T` 09:25 auction filter + `09:30:05` entry → `T+1` `09:31:30` exit.
- **Archetype C — Intraday / Multi-Day Trend (分时突破/趋势中军)**: Explicit pre-cutoff signal timestamp `t_sig` → strictly later executable quote `t_entry > t_sig` → fixed exit clock or rule.

### Stage 1 — Broad Baseline & Fast Falsification (全量日线基准与快速证伪)
1. Test the raw hypothesis on the **full daily/ladder window** (`his_bans` + `daily_kline_v1`, 120+ trading days) FIRST — never start on a 28-day tick window.
2. Always benchmark against the **same-day market peer baseline** (e.g., all other eligible `1B` stocks on the same dates `T`).
3. **Gate 1**:
   - If the broad hypothesis underperforms or loses money, **STOP parameter tweaking** and move immediately to Stage 2.

### Stage 2 — Winner/Loser Morphology & Phenomenon Narrowing (赢家形态解剖与现象收窄)
1. Inspect the actual winning vs losing days/stocks: *What structural market condition was present on winning days?*
2. Narrow the **phenomenon definition** using clear A-share structural rules (NOT arbitrary numeric cutoffs):
   - *Example (Phase 37D → 37E)*:
     - Broad: "Any diverged symbiotic partner of a 3B+ leader" → **Failed** (`-0.6%` to `-2.4%`).
     - Narrowed: "Dominant leader (`3B+`, theme highest, strong open, weak peers) sealed on `T` **AND** diverged symbiotic partner `F` **ALSO sealed `1B`** on `T`" → **Beat market `1B` baseline** (`+2.25%` vs `+1.29%`, `2B` rate `23.08%` vs `16.30%`, `0` unbuyable opens on `T+1`).
3. **Gate 2**: The narrowed phenomenon must beat the same-day peer baseline across the full 120+ day daily window AND remain buyable (non-one-word) at the target entry clock.

### Stage 3 — Multi-Dimension Factor Mining on the Narrowed Pool (窄池多因子挖掘)
Once the narrowed phenomenon has positive structural edge, mine strictly PIT-clean factors across **4 orthogonal dimensions** (adapt the specific features to the strategy archetype):
1. **Context / Structure (`T` EOD)**: e.g., leader height (`3B` vs `4B+`) & theme breadth for relays; trend slope / sector relative strength for trends; drawdown depth for mean-reversion.
2. **Target `F` Chip & Liquidity Structure (`T` EOD)**: `vol_ratio_5d`, `amt_T`, `pos20_prev`, `amp5`, `cap_yi`, `dde1_pct_prev`.
3. **Entry-Clock Confirmation (`09:25` Auction or `t_sig`)**: e.g., `L_t1_open_gap` (leader nuclear-button veto), `F_open_gap`, auction price-volume divergence (`auc_price_vol_div_24_20`).
4. **Macro / Sentiment Regime (`T` EOD)**: `mkt_lu_cnt_T`, `mkt_max_height_T`, EOD market temperature (`ICE <= 25°` vs `HOT`).

**Mandatory Statistical Checks**:
- Spearman rank IC + two-sided p-value against actionable targets (`y_oc`, `y_o2o`, `y_2b`).
- **Distribution-First Bucketing**: Tertiles or natural binary splits (`3B` vs `4B+`) — never hand-pick cutoffs.
- **Cross-Regime Consistency**: Split into >= 3 chronological sub-periods (e.g., May–Jul / Aug–Sep / Oct–Nov). Prioritize factors that win in **3/3 sub-periods** (e.g., `F_vol_ratio_5d <= 1.0` won all 3 periods!).
- **Case Inspection**: Print the full case table of the winning slice so a human can visually verify the morphology and spot tail-risk vetoes (e.g., `2026-11-19` `603030` `-9.83%` nuclear open).

### Stage 4 — Dual-Window Tick-Exact Backtest & Friction Stress (双窗口精确 Tick 实盘化验证)
Validate the top 2–4 clean, low-parameter variants on **BOTH** tick windows:
- **Window B (`stock_tick_history_2026.kaipanla_fenbi2`)**: `09:24:59–09:25:05` auction match, `09:30:00–09:30:30` trade entry (with one-word lock check), `T+2 09:31:30` & `09:45:00` exits.
- **Window A (`market_data1.stock_tick_v2`)**: `<= 09:25:05` auction snapshot, `09:30:05` `ap1/av1 > 0` entry, `T+2 09:31:30` & `09:45:00` `bp1/bv1 > 0` exits.

**Mandatory Robustness Table**:
- Non-overlapping capital sleeves, Top-K cap (deterministic rank), `0 / 20 / 35 / 50 bps` friction stress.
- `MaxDD %` and **`Ex-Best-1D Net %`** (must remain clearly positive after removing the single best day!).
- **Window B vs Window A split**: Both windows must be net positive.
- **7-Point PIT Audit Scorecard**: Zero `FAIL`.

### Stage 5 — Brutal Critique & Shadow Promotion Gate (锐评与影子池准入)
Before writing a single line of production code, run a brutally honest 4-point critique:
1. **Sample Size & Concentration**: How many active days? Does 1 trade carry an entire window?
2. **In-Sample vs OOS**: Were the factor rules discovered on the same dates? If yes, treat as **Shadow-only**, never live capital.
3. **Data / Tag Drift**: Do historical labels (e.g., `his_bans` first theme) match live EOD availability without drift?
4. **Sparsity Discipline**: Low-frequency strategies (e.g., 10–15% active days) die if humans loosen filters out of boredom.

**Shadow Promotion Checklist (when promoting to `engine_core/strategy_engine`)**:
- Wire universal **`in_key_monitoring` blacklist** exclusion.
- Reuse existing `strategy_engine` quote helpers (`09:30:05` / `09:31:30` / `09:45:00`) and graceful empty fallback if cache is missing.
- Unit tests covering core splits, nuclear-button veto, volume/amount filters, blacklist, and Top-K ranking.
- **Dual-Date Isolated Smoke Check** (no email, no prod ledger write):
  1. **Positive Trigger Date** (e.g., `2026-11-18` → triggers `600410 华胜天成`).
  2. **Veto / Skip Date** (e.g., `2026-11-20` → skips all 3 chip stocks due to `603030` `-9.83%` nuclear open).
- Register in `/home/exedev/core-data/shadow_strategies/strategies.json`, commit, and push to `origin/main`.

### Stage 6 — Shadow Lifecycle: Live Promotion vs Sunset Gate (影子池晋级与淘汰红线)
Every strategy in `strategies.json` must be audited against hard OOS lifecycle gates so dead strategies never clutter the shadow pool:
- **Promote to Live Capital**:
  - `>= 20` OOS Shadow trades (or `>= 2` calendar months for sparse strategies)
  - Net compounded return `> 0%` after 20 bps friction, MaxDD within budget, and live-vs-backtest slippage/tag drift verified.
- **Sunset / Disable (`"enabled": false`, preserve ledger archives & complete the 6-item retirement checklist in `production-lifecycle-sop`)**:
  - **Cross-Regime Falsification**: Fails net-negative across an extended historical tick window (e.g., `v1_h3_cont_2m`, `theme_peer_relay_0925`, `solo_vol3x_lift35`).
  - **Subsumption / Redundancy**: 100% strict subset of a stronger surviving pillar (e.g., `b1_low_pos20` subsumed into `b1_dual_green`; `r2_b1_ice25_s6` redundant with `c6_300_ice_pos20_top5`).
  - **Zero-Fill / OOS Bleed**: `0` fills across an entire 40+ day PIT window (e.g., `sym_3b_res_auc_pos`, `sym_vol_clean_res`), OR `>= 15` OOS Shadow trades with cumulative net return `< 0%`, OR Shadow MaxDD breaches `-15%`.

### Stage 7 — Unified Single-Account Position Sizing & Portfolio Stress (多柱统一仓控与组合压测, `C1684/C1685`)
Once multiple orthogonal pillars survive Stage 6 (currently the 3 live pillars: `b1_dual_green`, `c6_300_ice_pos20_top5`, `dt_s3_seat_follow`), **never size them with ad-hoc intuition or raw numerical Kelly on short samples**:
1. **Pre-register Structural Rule Families** (e.g., clock-locked morning/afternoon caps, single-stock $1/K$ cap `20%`, regime-conditional cap, consecutive-day raw-signal cooldown) and validate on verified per-stock EOD close prices (`0.00` RMB diff against standalone baselines).
2. **Shrinkage & Luck Stress Test**:
   - **5,000-Path Stationary Block Bootstrap** (`L=2`): compare single-path realized return vs Bootstrap median and P95 MDD to expose T+1 ordering luck (in `C1685`, aggressive `F2_FULL_CAP20_B100` shrank `-10.6%` under Bootstrap, while `F4_AB50_CAP20_B50_DTCOOL0` held minimal shrinkage with Calmar `5.36`).
   - **3D Parameter Plateau + 30-Day LOO**: verify smooth neighboring performance rather than an isolated spike.
   - **Board-Lot Reality Check**: simulate 50万 / 100万 accounts with 100-share A-share board lots to confirm zero material rounding drift.
3. **Productionize as Dedicated Unified Shadow Ledger** (e.g., `unified_ab50_dtcool0`) with fail-fast dependency checks on its underlying pillars.

---

## Reference Case Studies
| Study | Stage / Outcome | Key Lesson |
| --- | --- | --- |
| Phase 37 (Symbiotic `1B` Resonance) | Narrowed broad loss (`-35.6%`) to clean 3B+1B morphology → implemented `sym_*` → later retired (`C1680/C1686`) due to `0` fills on 42d PIT window | Even great narrow-pool ideas must face strict Stage 6 sparsity/OOS retirement |
| Phase `C1684/C1685` (Unified Portfolio) | Pruned 12 strategies down to 3 orthogonal pillars (`b1_dual_green`, `c6_300_ice_pos20_top5`, `dt_s3_seat_follow`) + `unified_ab50_dtcool0` | Simple structural caps (`50%` morning / `20%` single-stock / `dt` cooldown) beat numerical Kelly & drawdown brakes on Bootstrap stability |
