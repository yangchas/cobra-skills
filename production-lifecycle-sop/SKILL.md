---
name: production-lifecycle-sop
description: 量化生产生命周期标准化 SOP：规范“两库一总账”数据存储、无未来函数因子边界、策略准入契约、邮件合并/拆分布局及 guardiand 上线重启铁律，用于新策略/新因子/新数据源上线与交接。
---

# Production Lifecycle SOP（两库一总账与上线标准）

本规范承接 `strategy-discovery-sop`（Stage 5 之后）与 `opening-auction-factor-mining`（Tier 2–3），用于约束所有新策略、新因子、新数据源从研发毕业到生产上线（`engine_core` + `guardiand`）的全生命周期，杜绝中间文件膨胀、未来函数穿越及调度失步。

> **上下游边界说明（与研究挖掘 Skill 协同，不冲突）**：
> - **研究与回测期**（遵守 `strategy-discovery-sop` / `strategy-backtest-mining` / `pit-lookahead-audit`）：试验台账（`experiments.jsonl`）及研究归档允许存放在 `/home/exedev/validation/` 或会话 `scratch/`；
> - **生产落地期**（遵守本 SOP）：严禁将研究期中间切片带入 `/home/exedev/core-data/`，生产运行统一走下方“两库一总账”。

---

## 一、数据标准：“两库一总账”，严禁中间文件膨胀

1. **唯一存储拓扑**：
   - **历史事实总账 $\to$ TDengine**：日线 K 线、分时 Tick、龙虎榜、重点监控等结构化历史事实统一直接入 TDengine，禁止在磁盘再额外开目录复制 `.jsonl.gz` 中间文件。
   - **盘中实时总账 $\to$ Redis**：当日盘口、热板、DDE、涨停池统一走 Redis（`core:cache:data:*`），必须设置 TTL 自动过期，不占用持久磁盘。
   - **每日盘前运行总账 $\to$ `preopen_market_history/<YYYY-MM-DD>.json`**：每天 `08:45` 生成的唯一一份轻量总账（几十 KB），供 `09:26` / `09:32` / `09:46` 盘中统一只读，禁止拆新文件。
2. **号段分层铁律（因子层全覆盖 vs 策略层可切片）**：
   - **全市场公共因子层**（监管偏离度、情绪温度、市场广度、指数基准）：必须完整覆盖 `00/60`（主板）、`300/301/302`（创业板）、`688/689`（科创板）、`8/4/92`（北交所），禁止硬编码局部前缀导致新股或新号段（如 `302132`）崩溃。
   - **策略选股层**：可在公共因子基础上按策略研究结论自由切片（如仅做主板 `00/60`）。
3. **总账时效监控（SLA）**：
   - 依赖 TDengine 的盘后/盘前任务，必须显式校验目标日期行集非空；盘中 `td_sync` 滞后时必须标记降级或走规范化兜底，防止拿上午过期切片当全天收盘。

---

## 二、因子标准：严格 PIT 与“算而不存”

1. **强制声明 `as_of_cutoff`**：
   - **盘前因子（`T-1` 收盘产出）**：`cutoff = prev_date 15:00`（如监管偏离度、重点监控、龙虎榜），统一在 `08:45` 算完并合入每日唯一的 `preopen_market_history/<date>.json`。
   - **竞价因子**：`cutoff = T 09:25:05`。
   - **早盘因子**：`cutoff = T 09:45:30`。
2. **防未来函数铁律**：
   - `09:25` / `09:30` / `09:32` 买入的策略**严禁**挂载 `09:45` 才产出结果的 Regime（如 `WeatherSoloRegime` 不可直接作为 09:26 盘前门控）。
   - 回测与实盘必须调用同一套因子函数，且输出需携带 `benchmark_mode` 或 `source_cutoff` 元数据。
3. **算而不存原则**：
   - 能在内存中基于总账秒级算出的衍生因子，绝不单独落盘。

---

## 三、策略准入与增删全套契约（声明式配置 + 6 联单铁律）

任何新策略注册进 `engine.py`（`all_strategy_specs`）前必须完整声明 `StrategySpec` 能力元数据（`display_name`、`short_name`、`mail_slots`、`sell_time_label`、`data_needs`、`uses_ice_gate`、`uses_sector_funnel`、`strict_buy_quotes`、`strict_execution_fallback`），并明确：
1. **Regime 门控与时点对齐**：门控截止时间 $\le$ 买入时间。
2. **买卖精确切片**：明确 `buy_quotes_attr`、`sell_quotes_attr` 与 `lu_hold` 涨停持股规则。
3. **监管预警联动**：必须明确当 `preopen_market_history` 中 `high_board_crowd_alert == True`（昨日正向严重异动 $\ge 3$ 家）时的处理动作（降仓、缩减 Top-K 为 1、或空仓）。
4. **发信归属档位**：通过 `mail_slots` 纳入固定邮件窗口之一；`adapters.py` / `cli.py` / `mailer.py` 将按元数据自动驱动数据查询、邮件渲染与静默跳过。
5. **影子验证与双层开关**：在 `strategies.json` 中支持 `"enabled"`（是否跑选股/账本）与 `"email"`（默认等于 `enabled`；设 `false` 可后台静默跑影子账本但不进邮件）；新策略可先 `enabled=true, email=false` 静默观察，确认无误再开 `email=true`。
6. **统一组合适配**：`unified_ab50_dtcool0` 在 `strategies.json` 中通过 `"pillars"` 与 `"params"` 配置子柱清单和仓控参数，运行时自动取 `pillars ∩ enabled` 动态运行。

**策略新增/退役必须同步收口全套 6 联单（严禁只改开关留僵尸）**：
1. `/home/exedev/core-data/shadow_strategies/strategies.json`（配置 `enabled`、`email`、`pillars`/`params` 与退役说明，历史账本保留留档）；
2. `engine.py` / `unified_portfolio.py`（注册或维护 `StrategySpec` 声明式元数据与组合规则）；
3. `adapters.py`（核验 `data_needs` 动态裁剪生效，确保关闭/退役策略不白扫 `limit_up_detail_v1`、`plate_members` 或无用 Tick 切片）；
4. `cli.py`（核验该时段全关或全部 `email: false` 时静默跳过发信，不发空邮件）；
5. `mailer.py`（核验中文展示名、条件区块隐藏及单测硬契约，绝不出现关闭策略残留或“未知/板块未知”）；
6. `/home/exedev/core-data/guardian-native/config.json`（若涉及独立调度事件，同步启停事件并清理遗留的 `depends_on` 依赖）。

---

## 四、邮件收发边界（单一事实源引用）

遵循 **“实时策略与大盘看板解耦，盘前合发、盘中汇总、盘后复盘”**。
- 完整的全天邮件时段表（策略邮件 `mailer.py` vs 大盘看板 `engine_core/email_board.py`）、盘中数据链与 UI 单测硬契约，统一维护于 **[mail-pipeline-and-ui-spec.md](../cobra-data-scheduler-atlas/references/mail-pipeline-and-ui-spec.md)**（本文件不重复抄表，防漂移）。
- 盘前实时状态与事件开关一律通过 `cobra-data-scheduler-atlas/scripts/inspect_live_state.py` 实测确认。

---

## 五、上线原子检查单（防“最后一公里事故”）

完整命令见 **[guardian-scheduler-and-phases.md](../cobra-data-scheduler-atlas/references/guardian-scheduler-and-phases.md)**。凡涉及生产变更，必须按顺序完成 3 项原子核验：
1. **统一单主仓与 5 关红队验收核查**：确认改动在独立 worktree 通过 `cobra-system-playbook` 的 5 关红队验收门禁后 `--no-ff` 合入干净的 `/home/exedev/repos/engine_core` `main`（全量策略、看板、`tickd` 均已统一归口此仓）。
2. **`guardiand` 校验 → 平滑重启 → `heartbeat.json` 核验**：校验输出 `VALID`、`SIGTERM` 后新 PID 存活、`heartbeat.json` 加载新 `config_version` 与 `config_hash`。
3. **`tickd` 发版核验（如涉及）**：`CORE_DATA_ROOT=/home/exedev/core-data bash make.sh --full --self-test` 全绿 → 独立 release 目录 + 原子软链 → `systemctl restart tickd` → 日志 `redis=ok | tdengine=ok | source=ok`。
