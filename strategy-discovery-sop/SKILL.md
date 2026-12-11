---
name: strategy-discovery-sop
description: End-to-end SOP for discovering, narrowing, factor-mining, backtest-auditing, and promoting A-share quantitative trading strategies from raw trading intuition to Shadow production, distilled from Phase 37, C1684/C1685, C1753-C1766 (egc45_expectation_gap), C1834-C1861 (tld_auction_lift), and C1865-C1879 (lkl_space_dragon + lkl_first_break_rebound).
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

## Core Principle: Narrow the Phenomenon First, Respect the `<= ~40d` Full Multi-Factor Data Boundary

> **Hard Data Reality (`2026-10-09+` Iron Law — Never Forget!)**:
> **Older than ~40 trading days (`< 2026-10-09`), Cobra has NO complete multi-factor data!**
> - `market_data1.stock_tick_v2` (L1 5-level bid/ask quotes) & `market_data1.auction_snapshot_v2` (`09:20/09:24/09:25` auction withdrawal/seal slices) start **`2026-10-09`** (~42+ trading days and growing daily).
> - Continuous multi-timepoint Kaipan `hot_plates` (real-time plate rankings, strength, `raw_fields[6]` main-force net flow, `raw_fields[12]` 5-min marginal flow) starts **`2026-10-29`** (~28+ trading days), and PIT `plate_members` version snapshots start **`2026-11-01`**.
> - `stock_tick_history_2026.kaipanla_fenbi2` (`2026-01-05 ~ 2026-09-29`) contains **ONLY bare trade prints** (zero auction withdrawals, zero L1 orderbook, zero multi-timepoint plate flows, zero PIT `plate_members`).
> - **NEVER** propose falling back to `>40d` / `120~143d` bare-price backtests for multi-factor ideas, and **NEVER** tell the owner to "wait 80–100 trading days". Instead: **never curve-fit numeric thresholds on a losing broad hypothesis** — dissect winner/loser morphology and causal market mechanism inside the real **`2026-10-09+` full multi-factor window**, restrict degrees of freedom (`<= 3–4` orthogonal structural axes), and validate via `H1/H2` split, `Ex-Best-1D`, 1D/2D parameter plateau, and 5,000-path Bootstrap before standalone Shadow rollout.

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

### Stage 0 — Hypothesis Framing, Universe Cleanliness & Timeline Anchoring (假设拆解、净池与时间轴锚定)
Before writing any SQL/Python, explicitly declare the **Strategy Archetype**, **Data-Horizon Track**, and **Physical Clock Separation**:
- **Archetype A — Relay / Resonance (连板/共振接力)**: `T` 15:00 EOD formation → `T+1` 09:25 auction confirmation + `09:30:05` entry → `T+2` `09:31:30` / `09:45:05` exit.
- **Archetype B — Regime / Mean-Reversion (冰点超跌/反转, e.g. `C6`)**: `T-1` 15:00 macro regime + `pos20` screen → `T` 09:25 auction filter + `09:30:05` entry → `T+1` `09:45:05` exit.
- **Archetype C — Intraday / Multi-Day Trend (分时突破/趋势中军)**: Explicit pre-cutoff signal timestamp `t_sig` → strictly later executable quote `t_entry > t_sig` → fixed exit clock.
- **Archetype D — Theme Expectation-Gap × Real-Time Flow × Big-Capital Capacity (题材预期差三态 × 多时点主力净流入 × 大资金容量蓄水池, e.g. `egc45_expectation_gap`, `C1753–C1766`)**:
  - Track theme state transitions (`昨收 15:00 → 09:28 → 09:45` rankings & Kaipan `raw_fields[6]` main-force net flow) + require **Big-Capital Capacity Reservoir (`ROOM_45`)** (`>=6` unsealed `>=8亿` carriers trading `>=1.5亿` by `09:45`, total unsealed `>=5亿` carrier turnover `>=30亿`) so big money has room to enter rather than suffocating in locked micro-caps.
  - Pair complementary sub-modes (e.g., `S1` weak-yesterday → strong-09:45 inflow + low overhead profit chips `<=0.40`; `S2` moderate-yesterday low-pos `pos20<=0.45` → deep low-open shakeout `-5.5%~-1.2%` + big-capacity inflow reflow above VWAP) with cross-theme bleed veto (`min_theme_net45 > -10亿`).
- **Archetype E — Auction Counter-Nuclear × Pool Scarcity × Trauma Memory (竞价反核 × 候选池稀缺门控 × 非对称创伤记忆, e.g. `tld_auction_lift`, `C1839–C1861`)**:
  - Strictly `<= T-1` kline + DDE pre-screen (`T-2 >= 6.5% & amt>=1亿`, `T-1 <= -5% & dde_ratio>=-10%`, strictly `00/60/300/301` only) → `09:20→09:24` above-water auction lift (`0 < chg_24 <= 4%`, `d_chg >= +0.3%`) → `09:25` limit buy (`+3%` cap) → `T+1 09:45` exit (no hyper-active conflict switch).
  - Gated by **two orthogonal non-MA structural switches**: (1) `<= T-1` **Pre-Filter Pool Scarcity (`pool_count <= 30`)** blocking market-wide meatgrinder crashes; (2) **Asymmetric Trauma-Memory State Machine** (`<= -5%` killer loss → sleep `OFF` until always-on filtered shadow prints a fresh `>= +5%` hero ignition stock, strictly `shadow_exit_date < trade_date`).
- **Archetype F — Space-Dragon Lifecycle × Regulatory Minefield Dual-Pillar (龙空龙双柱：换代真龙格局 + 高标首断反核, e.g. `lkl_space_dragon` + `lkl_first_break_rebound`, `C1865–C1879`)**:
  - **Opposite Exit Clocks by Mechanism**: Space-dragon relay (`lb_t1 >= 3 & >= mkt_max_lb - 1`, `amt_t1 > 5亿`) MUST hold via **`EOD LUHOLD`** (hold across limit-up closes, sell next morning `09:45` after first non-limit-up close; hold through regulatory suspensions to first resumed `09:45`), gated by **Non-Overwriting Previous 4B+ Broken-Dragon Height (`height_vs_brk4 != BELOW_PREV`)**; First-break counter-nuclear (`lb_t2 >= 3 & >= mkt_max_lb_t2 - 1 & not is_lu_t1`) MUST exit **`T+1 09:45`**, ranked by pure height + liquidity (`-lb_t2, -amt_t1_yi` — NEVER by auction jump!), gated by **Market 10-Day +80% Regulatory Minefield (`mkt_ge80_10d <= 2`)**. Zero same-day symbol overlap (`0.03` daily corr, `-0.17` corr vs `tld`).
- **Small-Card Decoupled Pipeline Discipline (`C1864–C1879`)**: Never cram panel freeze + scout + ablation + plateau + bootstrap (or 10+ production files) into one overloaded card. Split cleanly into **Freeze → Scout/Anatomy → Ablation → Plateau/Bootstrap/Correlation** (and **Core Engine → Adapters/CLI/Mailer/Redteam → Config Deploy** for production) so every card passes cleanly in one shot.
- **Account-Permission & Auction-Liquidity Lock on Day 0 (`C1853` Iron Law)**: Lock the owner's real tradeable board whitelist (**Main Board `00/60` + ChiNext `300/301` ONLY; zero `688/689` STAR, zero `8/4/92` BJ**) at Stage 0 of EVERY study—leaving `688` in backtests inflated `tld_auction_lift` (`6/17` trades!) and hid `31.5万` ultra-thin auction prints. Always audit `09:24/09:25` auction turnover (`<100万` thin-liquidity alert) before promoting any auction strategy.
- **Two-Card Decoupling for Short-Horizon Multi-Factor Panels**: When rich intraday feeds (multi-timepoint `hot_plates` + `chip_indicators_v1`) only cover ~25–45 recent trading days, **decouple Card 1 (Panel Build + Single-Variable Mechanism Proof + SHA256 Seal)** from **Card 2 (Account Backtest + Plateau + Bootstrap)**. Preserve real-time pagination misses (`<=1%`) as honest `NaN` — never zero-fill!
- **Universal 5-Day `N/C` IPO Exclusion (`C1764/C1766` Iron Law)**: Under registration-based rules, newly listed stocks have **no price limits for their first 5 trading days** (`N` / `C` prefix, `<5` prior daily bars). Exclude all stocks with `prior_bars_90d < 5` or `N/C` prefix from **every** cross-sectional mean (e.g. `div45 = top50_45 - med45`), theme capacity sum, and candidate pool — one `+393%` first-day IPO in Top-50 turnover inflates `top50_45` by `+7.8%` and triggers false market brakes (`5/7` raw `div45>=3.5` triggers in 42d were IPO artifacts!).

### Stage 1 — Broad Baseline & Fast Falsification (全因子窗口基准与快速证伪)
1. Test the raw hypothesis on the **real full multi-factor window (`2026-10-09+` L1+auction panel, or `2026-10-29+` when using multi-timepoint `hot_plates` flows)** FIRST (*only* pure 1-factor daily-K/ladder morphology checks without auction/orderbook/plate-flow ever touch `daily_kline_v1` `>40d` — never degrade a multi-factor hypothesis into bare prices!).
2. Always benchmark against the **same-day market peer baseline** (e.g., all other eligible stocks or active themes on the same dates `T`).
3. **Gate 1**:
   - If the broad hypothesis underperforms or loses money, **STOP parameter tweaking** and move immediately to Stage 2.

### Stage 2 — Winner/Loser Morphology & Phenomenon Narrowing (赢家形态解剖与现象收窄)
1. Inspect the actual winning vs losing days/stocks: *What structural market condition, entry clock, or multi-timepoint evolution trajectory was present on winning days?*
   - **Entry-Clock Pivot Before Parameter Tuning (`C1835/C1838 → C1842`)**: If a sound trading intuition loses across all factor buckets at `09:32/09:45` (e.g., N-pattern rebound alpha already finished between `09:25→09:45`), **shift the entry clock forward (`09:24→09:25`)** instead of curve-fitting `09:45` thresholds!
   - **Ablation Over Indicator Stacking (`C1842`)**: When multi-pillar indicator stacks (KDJ/RSI/BIAS + chip peaks) fail blind `H2`, run **single-pillar ablation** to strip lagging noise and retain only `<= 3` orthogonal structural axes.
   - **Forensic Turning-Point Anatomy — Hero vs Killer Inflection Stocks (`C1856–C1859`)**: When standard `T-1` macro gates (`EW>=MA20`, `MA5>=MA20`, `up_ratio`, `lu/ld`) fail to separate winning vs losing waves, list the chronological **Hero Ignition stocks (`>=+5%`)** vs **Killer Nuclear stocks (`<=-5%`)** and check two structural non-MA gates:
     1. **`<= T-1` Candidate Pool Scarcity (`pool_count <= cap`)**: A sudden explosion in the pattern's own `<= T-1` pre-filter pool (e.g., `>30` stocks simultaneously crashing after a big up-day) signals a market-wide meatgrinder (`23.5%` WR, `-3.30%`/day)—strictly count from `<= T-1` data (never filter by `T`-day suspension!).
     2. **Asymmetric Trauma-Memory State Machine (`K <= -5%` fuse → always-on filtered shadow `H >= +5%` hero reboot)**: Test whether extreme killer losses leave contagious negative memory (e.g., `P(W | prev <= -4%) = 18%` vs `56%` after `>= +5%`). Benchmark against fixed-day cooldown (`COOL_1/2/3`) and enforce **strict causality (`shadow_exit_date < trade_date` + same-day counterfactual test)**.
2. Narrow the **phenomenon definition** using clear A-share structural rules (NOT high-dimensional numeric curve-fitting):
   - *Example A (`egc45_expectation_gap`, `C1753 → C1766`)*: Broad theme inflow chased locked micro-caps → Narrowed to **Big-Capital Capacity Reservoir (`ROOM_45`) + Weak-Yesterday/Strong-09:45 Expectation Gap (`S1`) + Low-Pos Shakeout Reflow (`S2`)** → clean `+31.79%` across 26 full-factor days (`63/63` plateau).
   - *Example B (Phase 37D → 37E pure daily relay)*: Broad symbiotic partner failed (`-2.4%`) → Narrowed to dominant `3B+` leader + partner sealed `1B` (later retired at Stage 6 when 42d PIT window produced `0` fills).
3. **Gate 2**: The narrowed phenomenon must beat the same-day peer baseline across the full multi-factor window (`H1` and `H2` both positive) AND remain buyable (non-one-word, liquid `ap1/av1 > 0`) at the target entry clock.

### Stage 3 — Multi-Dimension Factor Mining on the Narrowed Pool (窄池多因子挖掘)
Once the narrowed phenomenon has positive structural edge, mine strictly PIT-clean factors across **4 orthogonal dimensions** (adapt the specific features to the strategy archetype):
1. **Context / Structure (`T` EOD)**: e.g., leader height (`3B` vs `4B+`) & theme breadth for relays; trend slope / sector relative strength for trends; drawdown depth for mean-reversion.
2. **Target `F` Chip & Liquidity Structure (`T` EOD)**: `vol_ratio_5d`, `amt_T`, `pos20_prev`, `amp5`, `cap_yi`, `dde1_pct_prev`.
3. **Entry-Clock Confirmation (`09:25` Auction or `t_sig`)**: e.g., `L_t1_open_gap` (leader nuclear-button veto), `F_open_gap`, auction price-volume divergence (`auc_price_vol_div_24_20`).
4. **Macro / Sentiment Regime (`T` EOD)**: `mkt_lu_cnt_T`, `mkt_max_height_T`, EOD market temperature (`ICE <= 25°` vs `HOT`).

**Mandatory Statistical & Data-Hygiene Checks**:
- Spearman rank IC + two-sided p-value against actionable targets (`y_oc`, `y_o2o`, `y_2b`, `fwd1d_l1_net`).
- **Filter Selectivity & Unit-Scale Audit (`C1755→C1756` Guardrail)**: Print empirical quantiles (`p10/p50/p90`) and exact pass-rate `%` for **every** filter before running portfolio sims. Any filter with `100%` or `0%` pass-rate indicates a unit bug (e.g., `chip_indicators_v1.profit_ratio` is `[0, 1]`, so `<= 40.0` silently passed 100% of stocks including money-losing `>0.40` overhead-supply traps!).
- **Per-Board Non-Null Coverage Audit (`C1762→C1763` Guardrail)**: Whenever joining any auxiliary feature table, print non-null coverage separately by board (`MB / CYB / STAR / BJ`). Never let an auxiliary table with `STAR 688 = 0%` coverage silently shrink your backtest stock pool while live code computes all boards!
- **Authoritative Open-Price & Proxy Error Check (`C1756` Guardrail)**: For post-09:30 intraday strategies, compute opening return from continuous tick `o_milli / pc_milli - 1` (`0` missing, `0.0` error vs exchange open). Never backfill missing `09:25` auction packets with `09:24` `ret_24` (`p90 |ret_24 - open_ret| = 2.81%` creates fake low-open signals). Any fallback proxy must report `p50/p90/max |proxy - truth|` before adoption.
- **Brake Trigger Day-by-Day Attribution (`C1764` Guardrail)**: For any market-wide brake/veto (e.g., `div45 >= 3.5`), print **all triggered dates and top contributing symbols** to verify it blocks genuine market risk rather than single-stock IPO/resumption outliers (and avoids lucky single-day IPO dodges like `2026-11-03`).
- **Distribution-First Bucketing & Cross-Regime Consistency**: Use tertiles or structural splits across chronological halves/tertiles (`H1 / H2`), and print full trade case tables for human-eye pathology review.
- **State-Machine Collapse & Regulatory Game Audit (`C1865–C1869` Guardrail)**:
  - Immediately inspect empirical state counts after building any leader/cycle tracker — a naive single-slot "previous top dragon" tracker collapsed `130/131` days to `ALIVE_LU` because daily alive `3B` stocks overwrote broken `4B/5B/7B` dragons! Always separate **yesterday top feedback (`yest_top_status`)**, **last broken `>=3B`**, and **last broken `>=4B` (`last_brk4` — updated ONLY on actual break)**.
  - Quantify A-share regulatory pressure strictly `<= T-1` PIT via: live `key_monitoring_daily_v1` active/new counts (`ts == T-1`), recent `>=4B` regulatory suspensions, **Market 10-Day +80% Regulatory Minefield (`mkt_ge80_10d_cnt_t1`)**, individual distance to 10-day `+100%` redline (`HEADSTRONG_CROSSED / DODGE_CONTROL / AT_REDLINE_TODAY / SAFE_BELOW`), and **Market Headstrong Litmus (`TOLERATED` vs `SMASHED`)**.
- **Ranking-Key Direction & Cross-Archetype Gate Hygiene (`C1870–C1872` Guardrail)**:
  - Always run a **3-way ranking ablation** before tuning filters — ranking `L3` first-break stocks by auction jump (`-d_chg_20_24`) put fake-up traps at Rank #1 (`+4.6%`), while pure height + liquidity (`-lb_t2, -amt_t1_yi`) jumped bare 0-filter 40bps return to **`+130.4%`**!
  - Never blindly copy a gate across archetypes (trauma memory rescued `tld`, but cut `lkl_space_dragon` from `+491% → +169%` by missing post-washout dragon handovers), and always check **`Top1` vs `Top2` gate consistency** to spot single-slot sampling luck early.

### Stage 4 — Full-Factor Tick-Exact Backtest & Friction Stress (全因子窗口精确 Tick 实盘化验证)
Validate the top 2–4 clean, low-parameter (`<= 3–4` degrees of freedom) variants directly on **Window A (`market_data1.stock_tick_v2` + `auction_snapshot_v2`, `2026-10-09+`, joined with `2026-10-29+` multi-timepoint `hot_plates` when using real-time plate flows)**:
- Enforce exact `<= 09:25:05` auction snapshot / `t_sig` feature cutoff, `ap1_milli > 0 and av1 > 0` buyability at entry, and `bp1_milli > 0 and bv1 > 0` sellability at exit.
- *(Legacy note: `stock_tick_history_2026.kaipanla_fenbi2` `< 2026-10-09` lacks L1 bid/ask quotes, `09:20/09:24` auction withdrawals, multi-timepoint `hot_plates`, and PIT `plate_members` — NEVER force multi-factor or market-evolution strategies onto `kaipanla_fenbi2`!)*
- **Mandatory Long-Span Cross-Regime Blind OOS Test for Pure-Price/DDE Strategies (`C1854–C1859` Rule)**: Whenever a surviving strategy uses **ONLY `daily_kline_v1` + `daily_dde_v1` + bare auction/trade prints** (zero dependency on 5-level orderbook, `hot_plates`, or `plate_members`), you **MUST** immediately stress-test it across the full **`2026-05-12+` (~133d+ bull/bear cycle via `kaipanla_fenbi2` + `original_stock_tick_v2` + `stock_tick_v2`)** using `20 / 40 / 60 bps/side` friction (to cover tick-vs-ask1 spread) and strict `>= 09:25:00` official open prices (never `09:24:57` virtual prints!). Any execution/sizing add-on (e.g. conflict-switch, leverage, limit-up hold) that fired `< 10` times in a 30d window MUST pass this long-span OOS test (`V4` conflict-switch looked `+81%` on 3 events in 30d, then crashed `-46.02%` on 19 events in 103d blind OOS!).

**Mandatory Execution & Robustness Table**:
- **Strict Sub-Window Separation for `09:45` Sync-Switch (`C1756→C1757` Iron Law)**: Never share the same quote sub-window (e.g., `09:45:43~09:45:59` `LAST_ROW`) for both overnight sells and new buys — 2-second timestamp inversions (`09:45:56` buy < `09:45:58` sell) create negative intraday cash! Enforce physical buffer **`ts_sell <= 09:45:05` (`quotes_094500`) < `t_signal <= 09:45:40` < `ts_buy >= 09:45:43` (`quotes_094545`)** and assert event-sorted **`INTRADAY CASH NEGATIVE EVENTS == 0`** + 100% raw TD quote verification on every trade.
- **Strict `09:24` Decision vs `09:25` Execution & Order-Type Parity Audit (`C1878` Iron Law)**:
  - For any `09:24` auction signal (`tld`, `lkl`, ChiNext 20cm), **NEVER** filter historical backtests solely by `buy25_ok == 1` (`09:25` unsealed) — stocks sealed limit-up at `09:24` (`chg_24 >= limit_pct - 0.3`) that crack open at `09:25` leak a real 1-minute lookahead (`+485% → +343%`!) because the live `09:24:20` selector skips them! Always freeze BOTH `buy24_ok` (`09:24` unsealed decision) AND `buy25_ok` (`09:25` unsealed fill), simulating missed fills when a `09:24`-selected stock seals by `09:25`.
  - Explicitly benchmark **limit-up sweep order (`limit_up_t`, fills at `px_25` iff `buy25_ok == 1`)** vs **`+3%` limit cap (`px_24 * 1.03`)** from Day 1 — final-45-second jumps (`+3.5%~+10%`) silently drop ~1/3 of high-momentum dragon winners under a tight `+3%` cap (`+343% → +88%`).
  - For multi-day `LUHOLD` strategies, explicitly hold through regulatory trading suspensions (`停牌核查`) and settle at the first resumed trading day's `09:45` (recording `exit_suspend_delay_days`), with right-censoring cutoff before the final calendar day.
- **Exit-Clock & Combining Ablation**: Benchmark `T+1 09:45:05` vs `T+1 Close` vs `T+2`, and compare fixed `50%/50%` sleeves against **deduplicated union with single-stock cap `min(1/3, 1/m)` (`UNION_CAP33`)** (avoids single-pick over-concentration while utilizing idle capital cleanly).
- Non-overlapping capital accounting, `20 / 40 / 60 / 80 bps` friction ladder, `MaxDD %`, **`Ex-Best-1D Net %`**, `H1 / H2` split, **1D + 2D ±20% Parameter Plateau**, and **5,000-Path Stationary Block Bootstrap** (`shrinkage`, `P05`, `P(Ret>0)`).
- **7-Point PIT Audit Scorecard**: Zero `FAIL`.

### Stage 5 — Brutal Critique & Shadow Promotion Gate (锐评与影子池准入)
Before writing a single line of production code, run a brutally honest 4-point critique:
1. **Sample Size & Concentration**: How many active days? Does 1 trade carry an entire window?
2. **In-Sample vs OOS**: Were the factor rules discovered on the same dates? If yes, treat as **Shadow-only**, never live capital.
3. **Data / Tag Drift**: Do historical labels (e.g., `his_bans` first theme) match live EOD availability without drift?
4. **Sparsity Discipline**: Low-frequency strategies (e.g., 10–15% active days) die if humans loosen filters out of boredom.

**Shadow Promotion & Day-1 Live Audit Checklist (`engine_core/strategy_engine`)**:
- **Default Opt-In (`enabled=False` in code)**: Keep clean-room default whitelist intact; activate solely via `strategies.json` backup card. For strategies discovered on short (`<60d`) multi-factor windows, **deploy ONLY as a standalone Shadow account** — never merge into `unified_ab50_dtcool0` until `>=20` OOS Shadow trades validate edge across regimes.
- **Live Execution Lag Awareness (`09:45:57` Ledger vs `09:48:40` Email)**: `tickd` stops recording ticks at `09:45:59` while `guardiand` triggers `shadow_strategy_0946` at `09:48:30`; therefore `09:45` strategies meant for human follow-ability MUST restrict to liquid capacity carriers (`prev_amt_yi >= 5亿`) and cap chase height (`ret_45 <= +6%`).
- **Fault Isolation & On-Demand Loading**: New data loaders (`hot_plates` Redis→TD→disk, `chip`, `t4545`) must execute `0` queries when disabled/drained, and degrade gracefully (`EGC45_OFF`) on upstream errors without crashing existing pillars or blocking overnight sells.
- **Cross-Tier Multi-Date `LIVE_REPLAY_PARITY` Gate (`C1763`)**: Before merging to `main`, call `load_live_shadow_snapshot(..., shadow_dir='/home/exedev/core-data/shadow_strategies', extra_needs=...)` (zero temporary `shadow_dir` files!) across `>=4` historical dates spanning disk, TD archive, Redis, trigger days, and brake days, asserting **100% exact symbol-and-order parity** with the verified research ledger, plus `scripts/redteam_gate.py --check-live` (`REDTEAM_GATE: PASS`).
- **Mandatory Day-1 Post-Run Forensic Audit (`C1764`)**: Immediately after the strategy's first live `09:48:30` run, decompose its live regime metrics, brake triggers, and candidate funnel against raw market tape to catch live-only edge cases (such as Day-1 IPOs or new data formats) on Day 1 rather than weeks later.
- **EOD Pre-Alert + Auto-Gated Signal + Historical State Seeding (`C1860–C1861`)**: For sparse gated strategies, pair an **EOD next-day watch block** (using EOD-available upper bounds if DDE lands overnight at `02:00`) with **silent auto-gating at execution time** (`09:24` sends ZERO email on `0` picks, `pool_overflow`, or `trauma_sleep`). Any state-machine strategy MUST have its historical state file (e.g., `tld_trauma_state.json`) **seeded from verified recent closed events before Day-1 launch** so it never falsely starts `ON` during a live trauma/cooldown period.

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
| Phase `C1753–C1766` (`egc45_expectation_gap`) | Mined `09:45` theme expectation-gap × Kaipan net inflow × big-capital capacity (`ROOM_45`) dual-mode (`S1+S2`, `UNION_CAP33`): clean-IPO 26d `+31.79%` (`MDD -6.91%`, `63/63` plateau, Bootstrap `95.98%`, `0%` 3-pillar overlap) → live standalone Shadow | Caught 5 subtle traps via human-eye & live audits: `[0,1]` `profit_ratio` scale, `ret_24` vs tick `o_milli` open error, `09:45:05` sell / `09:45:43` buy 38s buffer, auxiliary-table `688` `NaN` drift, and `<5d` `N/C` IPO pollution in `div45` (`5/7` brakes were IPOs!) |
| Phase `C1834–C1861` (`tld_auction_lift`) | Pivoted from falsified `09:45` micro-cluster (`C1835`) & `09:32/09:45` N-pattern (`C1838`) → `09:24→09:25` auction counter-nuclear (`C1842/C1843`, `18/18` plateau) → caught `688` account mismatch (`C1853`) & `-46%` 103d blind-OOS crash (`C1855`) → forensic turning-point anatomy uncovered `<=T-1` Pool Scarcity (`<=30`) + Asymmetric Trauma Memory (`K=-5%/H=+5%` filtered shadow) on `V5` (no switch): 103d blind OOS `+27.59% / 40bps +21.13%`, 133d `+83.05% / 40bps +71.02%`, MDD `-10.50%`, Calmar `7.91` → live Shadow with EOD watch alert & seeded `OFF` state | Clock-shift beats threshold-tuning; pure kline+DDE+tick winners MUST face 133d bull/bear OOS stress (exposing small-N conflict-switch mirage!); when macro MAs fail, inspect **pool scarcity** and **extreme trauma memory (`shadow_exit_date < trade_date`)**; always lock `00/60/300/301` on Day 0 and seed live state machines before launch |
| Phase `C1865–C1879` (`lkl_space_dragon` + `lkl_first_break_rebound`) | 131d bull/bear 4-path scout + fixed non-overwriting 3-layer previous-dragon tracker + live `key_monitoring_daily_v1` / 10d+80% regulatory minefield / dodge-vs-headstrong game → dual ultra-low-DOF pillars: `lkl_space_dragon` (2 axes: `height >= prev_4B`, `amt > 5亿`, `EOD LUHOLD`, `53/54` plateau, 40bps strict-09:24 `+343.5%` / `C1871 +485%`, `99.76%` Bootstrap) + `lkl_first_break_rebound` (1 axis: `mkt_ge80_10d <= 2`, pure height+amt rank, `T+1 09:45`, 40bps strict-09:24 `+227.0%` / `C1871 +253.8%`, `8/8` positive months, `98.56%` Bootstrap); 50/50 portfolio `+369.4%`, `99.98%` Bootstrap, `0.03` daily corr, `-0.17` vs `tld` → live Shadow (`config_version=71`) | Always audit state-machine distributions (`ALIVE_LU` collapse catch!), ranking-key direction (`+4.6% → +130.4%` bare jump!), opposite exit clocks (`LUHOLD` vs `T+1`), regulatory minefield & dodge/headstrong games, **strict `09:24` vs `09:25` unsealed parity + limit-up vs `+3%` order-type gap**, suspension hold-to-resumption, and Top1/Top2 gate consistency |
| Phase `C1938–C1942` (`router_v2_0_sharp` Tiered Sharp Router) | 6 sharp pillars (`lkl_space_dragon` 50% `LUHOLD`, `lkl_first_break_rebound` 30%, `cyb_20cm_space_1b` 30%/15%, `tld_auction_lift` 30%, `dt_s3_seat_follow` 25%, morning total `<=65%`, `09:45` sell-first recycle into `egc45_evo_gated <=80%` / single `1/3`): 27d unconstrained panel 40bps `+66.14%`, `H1 +21.11% / H2 +37.18%`, `Ex-Best-1D +53.26%`, `MDD -7.82%`, 5,000-path Bootstrap median `+66.80%`, `P(Ret>0) 99.82%` → live Shadow (`router_v2_0_sharp`) | Keep individual pillars' sharp regime gates intact + cross-clock structural caps (`morning_cap=0.65`, `egc_cap=0.80`) instead of stacking redundant macro total-exposure brakes or lagged drawdown/Kelly sizing |
