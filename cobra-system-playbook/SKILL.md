---
name: cobra-system-playbook
description: >-
  Master operating playbook and owner collaboration handbook for the Cobra A-share quantitative trading system.
  Use this skill at the start of any complex strategy research, bug investigation, architecture refactor,
  mail/UI upgrade, or production rollout in `/home/exedev/repos` so the agent automatically matches the owner's
  working cadence, prompt cues, dispatch boundaries, verification habits, and skill routing without needing re-explanation.
---

# Cobra System Playbook（系统推进总控规范与协作心法）

本 Skill 固化项目负责人推进 Cobra A 股量化系统的完整心法、标准状态机、Skill 路由表与运行时拓扑，让任意新会话 Agent 无需反复口述背景即可直接按同一套工程与投研标准推进工作。

---

## 一、老板推进系统的核心习惯与“暗号词典”

项目负责人的指令极简、高频、直击要害。遇到以下高频提问时，**必须按对应标准动作响应**（详见 [owner-prompts-and-anti-patterns.md](./references/owner-prompts-and-anti-patterns.md)）：

| 老板高频指令 | 真实意图 | Agent 必须执行的标准动作 |
| :--- | :--- | :--- |
| **“对齐一下我的目的”** | 发现 Agent 偏离原目标或在治标不治本 | 暂停改代码；用 3~5 行复述终极目标、现状卡点、为什么旧方案没闭环，待确认后再定方案 |
| **“不要直接改，先去调研根因和连锁反应”** | 防止拍脑袋试改引入连锁回归 | **纯只读排查**：查源码 + 查真实 TD/Redis/日志数据 + 测真实耗时 + 列出调用方/单测/回测口径影响半径，**绝不先派写卡** |
| **“锐评一下”** | 要去滤镜、讲真话、防自嗨与过拟合 | 禁用套话和彩虹屁；直接刺破最大盲区、单路径运气、回测/实盘口径漂移、架构割裂，**连自己刚提的方案一起自批** |
| **“逐个推进，每推进一个都要验收”** | 拒绝巨无霸大卡和黑盒合并 | 一次只派 1 张边界清晰的小卡 → 读卡报告 + 审 diff + **跑真实数据/TD 只读验算** + 复跑单测 → 合并 `main` 后再进下一张 |
| **“审计一下”** | 上线前的对抗性红队自查 | 以“试图把刚上线系统打挂”的视角查：周一冷启动、`09:00` 刷版本缓存失效、ST 刷新周期、写库碰撞、进程 PID/`heartbeat.json`、git 脏状态 |
| **“策略增删是全套的”** | 杜绝只改开关留僵尸代码与过时文案 | 核对 6 联单：`strategies.json` → `engine.py` → `adapters.py` 裁无效查询 → `cli.py` 停发硬保护 → `mailer.py` 文案/标题/展示 → `guardian-native/config.json` 调度与依赖 |

---

## 二、标准推进 7 步状态机（绝不跳步）

```text
[1. 只读调研] ──▶ [2. 目的对齐 & 连锁评估] ──▶ [3. 派卡执行(独立worktree)]
                                                        │
     ┌──────────────────────────────────────────────────┘
     ▼
[4. 5关红队验收 & 审Diff] ──▶ [5. --no-ff合并 & 复跑单测] ──▶ [6. 原子上线SOP] ──▶ [7. 实盘巡检]
```

### 合并 `main` 前强制 5 关红队验收门禁（Step 4 机器硬拦截，缺一不合）
**绝不把“跑通正向单测”当验收**；每张生产代码/配置卡合并 `main` 前，主代理**必须执行机器硬门禁脚本并拿到 `REDTEAM_GATE: PASS`（退出码 `0`）**：
```bash
/home/exedev/services/engine-next/shared/venv/bin/python \
  /home/exedev/repos/.worktrees/Cxxxx/scripts/redteam_gate.py --check-live
```
该脚本自动锁死以下 5 关（同时禁止通过 `PYTEST_ADDOPTS` 绕过）：
1. **跨日状态转移关（State-Transition）**：凡改策略/仓控/开关，必测 **`T-1` 带真实隔夜持仓 → `T` 日切开关（`on / drain / off / email=false`）**，严禁只测空仓单日快照。
2. **产物下游扇出关（Downstream Consumer Audit）**：凡改任何持久化产物（`daily_summary`、`strategies.json`、`preopen_market_history`、TD 表、Redis Key），合并前必全仓 `grep` 并跑下游集成测试（含大盘复盘 `email_board._render_shadow_strategy_section` 等跨模块读者）。
3. **二维真值表 + 负向断言关（Matrix + Negative Assertions）**：凡改配置开关，必须列出关键交叉组合矩阵，**强制断言负向禁止项**（`TDReader 0 次调用`、`发信 0 封`、`被关策略名与旧文案 0 处残留`）。
4. **干净最小配置关（Clean-Room Default Check）**：不能只拿全量生产配置测——必须额外用**“只写 1 行策略的最小配置文件”**和**“无配置文件”**跑一遍，专门炸出隐藏的错误代码默认值。
5. **单仓底盘 + 合并前红队 3 问**：校验 `guardian_handler`、`static_data_refresh`、`guardiand validate` 与 `strategies.json`，并主动自问：*① 怎么改配置或造边界数据能把刚写的代码打挂？② 全系统还有谁在读我动过的文件/表？③ 明日 `08:35–17:45` 实盘时间线哪一分钟冷启动或并发会翻车？*

### 派卡 vs 主代理直操硬边界（呼应全局规则）
- **必须派卡**（`/home/exedev/fw/cards/Cxxxx.md` + `/home/exedev/fw/bin/dispatch`）：
  - 生产源码新增/修改/退役（必须在 `/home/exedev/repos/.worktrees/Cxxxx` 独立分支，`COMMIT: yes`）；
  - 生产配置修改（`guardian-native/config.json`、`strategies.json` 等，必须先备份 `.bak` 并输出 `diff`）；
  - 跨多日历史回测、因子挖掘、Bootstrap/高原压测（写清 Python 路径 `/home/exedev/services/engine-next/shared/venv/bin/python`、`taos-cfg`、只读权限与统计口径；**牢记多因子全量窗口仅始于 `2026-10-09` 约 ~40+ 交易日，严禁幻觉 >40 天多因子回测**）。
- **主代理直接执行**：
  - 只读排查、实盘日志/账本/TD/Redis 核验、派卡前调研、派卡后审 diff 与真实数据复算、`git merge --no-ff`、清理 worktree、`tickd` 编译发版与 `guardiand` 校验平滑重启。
- **失败熔断铁律**：
  - 连续失败 **1 次**：先查根因（上下文缺失 / 单测契约未写清 / 卡过载），修正卡片后再派，严禁原样重跑；
  - 连续失败 **2 次**：**立即停派**，转入深度复盘并拆分小卡与用户对齐。

---

## 三、全工作区 Skill 路由总表（按场景自动激活）

| 任务场景 | 必读 Skill | 说明 |
| :--- | :--- | :--- |
| 查数据表、三方源、刷新频率、`guardiand` 调度、双邮件链路 | [cobra-data-scheduler-atlas](../cobra-data-scheduler-atlas/SKILL.md) | 查清 TDengine / Redis / 调度 / 邮件真相源，**禁止凭记忆猜表名和触发点** |
| 复盘今日/近期盘面、多时间点演化、查谁先砸盘/资金动向、情绪与心理推演 | [intraday-tape-forensic-review](../intraday-tape-forensic-review/SKILL.md) | **严禁只看日 K 偷懒**；必须用内置脚本实跑 `09:20→09:25` 竞价变脸 + `09:30→09:45` 逐分钟大成交资金 + 连板/昨日炸板/昨日热板演化 |
| 从交易直觉挖掘新策略、全因子窗口回测、统一仓控压测 | [strategy-discovery-sop](../strategy-discovery-sop/SKILL.md) | 在真实全因子窗口（`2026-10-09+`）内做机制归因、高原与 Bootstrap 压测 |
| 离散选股规则、Top-K、非重叠资金袖账本、摩擦力压测 | [strategy-backtest-mining](../strategy-backtest-mining/SKILL.md) | 标准 NumPy 账本模板与现役三柱相关性基线 |
| 竞价（09:15–09:25）与开盘（09:30–09:32）连续因子挖掘 | [opening-auction-factor-mining](../opening-auction-factor-mining/SKILL.md) | 因子 IC/IR、分层单调性、五支柱偏回归与三层晋级漏斗 |
| 任何回测、因子、板块映射、Regime 的未来函数审查 | [pit-lookahead-audit](../pit-lookahead-audit/SKILL.md) | 强制 7 项 PIT 评分卡，任何 `FAIL` 一票否决 |
| 新策略/因子/配置/`tickd`/`guardiand` 上线或退役 | [production-lifecycle-sop](../production-lifecycle-sop/SKILL.md) | 两库一总账、策略准入/退役全套 6 联单、上线原子检查 |
| 重构邮件、看板或前端页面 UI | [ui-ux-pro-max](../ui-ux-pro-max/SKILL.md) + [frontend-design](../frontend-design/SKILL.md) | 结合 `cobra-data-scheduler-atlas/references/mail-pipeline-and-ui-spec.md` 两段式审校 |

---

## 五、`strategy-ctl` 与 Shadow 补算防踩坑铁律（`C1944–C1945` 固化）

1. **禁止手工裸改 `strategies.json`**：统一使用 `/home/exedev/services/engine-next/shared/venv/bin/python -m engine_core.strategy_engine strategy-ctl`：
   - `--show`：一览全部策略的 `mode / email / router-pillar / max-exposure`；
   - `--mode on|off|drain`：自带持仓防误关保护（仍有 `ledger.positions` 时拒绝直接 `off`，除非显式 `--force`）；
   - `--email on|off`、`--router-pillar add|remove`、`--max-exposure <0..1|none>`、`--param <k=v>`：原子写并做数值边界校验。
2. **Shadow 账本当日补算规范（`C1944`）**：
   - 若需补算当日持仓卖出或新上线路由初始化当日账本，必须派数据修复卡（先备份 `.json/.jsonl` 与 `daily_summary`），**`SCOPE_WRITE` 必须包含 `market_evolution_history.jsonl`**，且直接调用**不带 `--email-to` 的 `shadow-run --trade-date YYYY-MM-DD`**（跳过已完成策略且不重发邮件）。

---

## 四、运行时拓扑防踩坑速查（单主仓 + 双守护进程）

1. **统一单主仓运行（`C1708` 已彻底终结 `engine_core-live` 双仓割裂）**：
   - `/home/exedev/repos/engine_core`（干净 `main` 分支，严禁在主仓直接开发，所有改码均走 `/home/exedev/repos/.worktrees/Cxxxx`）：**全量 `guardiand` 任务**（策略任务、`preopen_market_history_0845`、`static_data_refresh_0850`、`auction_seal_facts_0926`、`auction_report_0926`、`open_report_0935/0945`、`close_recap`、`night_recap`）与 **C++ `tickd` 源码**全部统一运行于此仓，合入 `main` 后全链路立即一致生效。
   - `/home/exedev/repos/engine_core-live` 已退出生产调度（仅作干净只读镜像留存，无任何 `guardiand` handler 指向）。
2. **双守护进程**：
   - **`tickd.service`**（C++ 行情核心）：当前软链 `/home/exedev/services/tickd/current/content/bin/tickd`，消费实时行情写 Redis + TD `stock_tick_v2`（**`09:45:59` 自动截停写库**）与 `auction_snapshot_v2`。
   - **`guardiand`**（时间驱动调度器）：二进制 `/home/exedev/core-data/guardian-native/guardiand`，配置 `/home/exedev/core-data/guardian-native/config.json`（当前 `config_version=68`），由 `supervisor.sh` 守护拉起，`SIGTERM` 平滑重启，通过 `state/heartbeat.json` 核验 `config_version` 与 `config_hash`。
3. **现役生产策略矩阵**（`/home/exedev/core-data/shadow_strategies/strategies.json`，`C1701–C1706` 已完成白名单解耦与全配置化）：
   - **核心三支柱 + 第 4 独立观察柱**：`b1_dual_green`（09:45 双模快打）、`c6_300_ice_pos20_top5`（09:30 冰点 20cm 抄底）、`dt_s3_seat_follow`（09:30 龙虎榜优质席位）为现役组合三支柱（代码无配置文件默认仅启用此 3 柱）；`egc45_expectation_gap`（09:45 题材预期差容量双模，`C1759/C1763/C1764` 上线）在 `strategies.json` 作为第 4 个独立单账户 Shadow 策略运行样本外验证。存在 `strategies.json` 时启用**严格白名单制**（未显式开启一律关闭，零僵尸复活）；
   - **统一单账户实盘组合**：`unified_ab50_dtcool0`（通过 `pillars` 与 `params` 插件化编排任意已注册早盘/盘中子柱，运行时按 `pillars ∩ enabled` 动态适配）；
   - **三态运行 + 独立发信开关**：
     - `"enabled": false` → 彻底跳过选股、TD 查询、账本与邮件；
     - `"mode": "drain"`（或 `"enabled": "drain"`）→ **只卖不买清仓过渡态**：有隔夜持仓时仅卖出并完成当日 EOD 结算，卖空后次日自动 0 查询静默关停；
     - `"enabled": true, "email": false` → 后台静默跑账本，**既不进策略邮件也不进 `daily_summary` / `17:40 close_recap`**；若子柱全设 `email: false` 而仅 `unified` 设 `email: true`，`09:26` 自动切为“统一组合早盘指令”模式正常发信；某时段无任何需展示策略时静默跳过且 0 次重 TD 查询。
   - 所有已证伪/冗余旧策略统一设 `enabled: false` 保留历史账本留档，绝不直接删历史文件。
4. **多因子数据时间窗死红线（永久记忆，绝不再犯）**：
   - **远于 ~40 个交易日（`2026-10-09` 以前）根本没有完整多因子数据**：L1 五档 `stock_tick_v2` 与竞价三切片 `auction_snapshot_v2` 始于 `2026-10-09`；连续多时点 `hot_plates` 实时板块资金流始于 `2026-10-29`；PIT `plate_members` 版本快照始于 `2026-11-01`；更早的 `kaipanla_fenbi2` 只有裸逐笔成交价量。
   - **严禁**提议“回退 120~143 天做多因子回测”或“等攒够 80~100 个交易日再研究”；一切多因子与市场演化研究必须在 **`2026-10-09+` 真实全因子窗口 + 每日持续落盘** 上立刻推进，靠低自由度结构机制、`H1/H2` 同向、`Ex-Best-1D`、高原与 `5,000` 路径 Bootstrap 锁死稳健性。
