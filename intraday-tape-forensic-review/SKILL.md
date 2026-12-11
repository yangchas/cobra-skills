---
name: intraday-tape-forensic-review
description: >-
  Authoritative multi-factor, multi-timepoint A-share intraday forensic market review SOP and executable script for Cobra.
  Use whenever the user asks to review today's or recent days' market tape ("复盘今天/上周盘面", "看演化过程",
  "为什么某分钟拐头/谁先砸盘", "资金究竟在干什么", "情绪怎么恶化", "心理推演", or multi-day capital/sentiment anatomy).
  Strictly prohibits lazy daily-K-line storytelling; mandates 09:20->09:24->09:25 auction withdrawal/seal analysis AND
  09:30->09:45 minute-by-minute heavy-turnover capital flow + high-board evolution.
---

# Intraday Tape Forensic Review（多因子多时间点盘口演化与资金心理复盘 SOP）

本 Skill 固化 Cobra 对 A 股单日与连续多日盘面的**盘口级实时取证复盘标准**，核心目标是回答三个实战问题：
1. **资金究竟在干什么？**（不只是看连板，必须同时盯住**开盘前 15 分钟大成交容量票 `Top50/Top100`** 谁在抢筹、谁在偷撤单、谁先开枪砸盘、谁在跨日出逃）；
2. **情绪与大众心理是怎么一步步演化的？**（从竞价撤单、前龙头核跌停挂尸、开盘接力衰减、抽血背离到踩踏的完整因果链）；
3. **实盘在 `09:25` 和 `09:45` 当下就能看到什么信号，用来指导买、卖或空仓？**

---

## 一、反偷懒四大铁律（违背任意一条即为不合格复盘）

1. **严禁拿日 K 和盘后 DDE 冒充盘中复盘**：`daily_kline_v1` 与 `daily_dde_v1` 只能用来验证收盘终局和跨日主线仓位，**严禁只看收盘涨跌幅和盘后 DDE 讲事后诸葛亮故事**。实盘在 `09:25` / `09:45` 根本看不到收盘数据，复盘必须先跑 `09:20→09:24→09:25` 竞价三切片和 `09:30→09:45` 逐分钟 L1 盘口！
2. **严禁只看连板不看开盘大成交资金、昨日炸板与昨日热板**：A 股 1.5 万亿+ 成交环境下，真正决定指数拐点与情绪生死的是 **开盘 15 分钟大成交容量票（`Top50 / Top100`）**、**连板高标**、**昨日炸板大票**与**昨日热板接力**的四轨共振/背离。每次复盘必须同时输出：
   - `09:30→09:35` 抢筹 Top10 在 `09:35→09:45` 的**续涨接力率**；
   - `09:30→09:35` 砸盘 Top10 在 `09:35→09:45` 的**反抽承接率**；
   - 拐点窗口（如 `峰值分钟 → 09:45`）按 **`增量成交额 × 跌幅`** 排序的**真实领砸元凶名单**，以及**昨日吸金百亿大票次日是否反手变砸盘元凶**的跨日对照；
   - **昨日成交 Top 5 炸板大票** 与 **昨日热板 Top 5** 在今日 `09:25 → 09:35 → 09:45 → 收盘` 的承接/核杀路径！
3. **严禁盲信 `limit_up_detail_v1` 最高连板高度**：该表历史上曾因连板空档提前截断漏掉高位总龙头（如 `2026-12-03` 漏掉 6B `000158 常山北明`）。复盘**必须用 `daily_kline_v1` 按真实板幅自算连板梯队**，再左连 `limit_up_detail_v1` 补充题材标签！
4. **严禁单秒快照盲断**：实测 `09:45:00` 与 `09:45:30` 之间 30 秒内全市场宽度可跳变 `10pp`（如 `2026-12-07` `34.3% → 44.3%`）。必须展示 **`09:30 → 09:31 → 09:33 → 09:35 → 09:38 → 09:40 → 09:45` 逐分钟曲线与每分钟成交增量**，识破“缩量冲高买盘枯竭”。
5. **严禁遗忘 ~40 日多因子边界与前 5 日无涨跌幅新股去噪**：
   - 完整多因子复盘数据（`auction_snapshot_v2` 竞价三切片 + `stock_tick_v2` 五档盘口）**仅始于 `2026-10-09`（近 ~42+ 个交易日）**，连续多时间点 `hot_plates` 板块资金流**始于 `2026-10-29`**；远于 `2026-10-09` 没有完整多因子数据，严禁幻觉 >40 天盘口演化回测；
   - 计算 `Top50` 权重均幅、抽血背离 `Top50 - Med` 与抢筹/砸盘榜单时，**必须剔除前 5 个交易日无涨跌幅限制的新股（前置日线 `<5` 根或 `N/C` 前缀）**，防止单只 `+300%~+400%` 首日新股（如 `2026-12-08` `301661`）把 `Top50` 虚抬 `+7.8pp` 造成伪抽血误判。

---

## 二、三剑合一标准取证、跨日演化与低 Token 情绪推演脚本（每次复盘必跑）

1. **大势情绪推演与预期差一键核销脚本 `sentiment_deduction_review.py`**（零 TD 查询、`< 1 秒` 极省 token：自动完成 **Step 0 昨日推演核销与 `09:45` 预期差定性** + **Step 6 生成并封存明日 `T+1` 可验证剧本**，并支持 `--backtest` 全量严格 Walk-Forward 盲测回测）：

```bash
# 收盘一键复盘核销昨日推演 + 生成并封存明日盲测剧本（极省 token，每次复盘先跑！）
/home/exedev/services/engine-next/shared/venv/bin/python \
  /home/exedev/repos/.agents/skills/intraday-tape-forensic-review/scripts/sentiment_deduction_review.py \
  --review 2026-12-08 --seal

# 盘中 09:45 一键对标昨晚封存剧本，1 秒判读正向超预期 / 符合剧本 / 负向不及预期
/home/exedev/services/engine-next/shared/venv/bin/python \
  /home/exedev/repos/.agents/skills/intraday-tape-forensic-review/scripts/sentiment_deduction_review.py \
  --intraday 2026-12-09

# 全历史严格 Walk-Forward 盲测回测（零前视，查 4 态剧本 & 预期差收益与失误归因）
/home/exedev/services/engine-next/shared/venv/bin/python \
  /home/exedev/repos/.agents/skills/intraday-tape-forensic-review/scripts/sentiment_deduction_review.py \
  --backtest --recent 14
```

2. **跨日多时点情绪演化增量记忆脚本 `market_evolution_ledger.py`**（增量归档每日 `09:20→09:45` L1 盘口 + `09:28→11:25→13:30→15:00` 板块资金流 + 完结恶化度与骗炮闷杀标记，永久免疫 TDengine 60 自然日滚动删表；已归档历史 0 查询，每日增量 `< 3 秒`）：

```bash
# 增量同步最新交易日（或刷盘中实时状态）并打印最近 7 日“恶化→骗炮→摆烂出清”演化矩阵
/home/exedev/services/engine-next/shared/venv/bin/python \
  /home/exedev/repos/.agents/skills/intraday-tape-forensic-review/scripts/market_evolution_ledger.py \
  --sync --recent 7
```

3. **单日/多日逐分钟个股与高标取证脚本 `forensic_tape_review.py`**（零写库、零 BaoStock）：

```bash
# 复盘单日（盘中/盘后均可，盘中自动回退 Redis q2:*）
/home/exedev/services/engine-next/shared/venv/bin/python \
  /home/exedev/repos/.agents/skills/intraday-tape-forensic-review/scripts/forensic_tape_review.py \
  --days 2026-12-07

# 复盘连续多日（看跨日资金与情绪演化链）
/home/exedev/services/engine-next/shared/venv/bin/python \
  /home/exedev/repos/.agents/skills/intraday-tape-forensic-review/scripts/forensic_tape_review.py \
  --days 2026-11-30,2026-12-01,2026-12-02,2026-12-03,2026-12-04,2026-12-07

# 快速复盘最近 5 个交易日
/home/exedev/services/engine-next/shared/venv/bin/python \
  /home/exedev/repos/.agents/skills/intraday-tape-forensic-review/scripts/forensic_tape_review.py \
  --recent 5
```

---

## 三、标准 7 步滚动闭环复盘输出框架（按序呈现，缺一不可）

### Step 0：昨日推演剧本核销与今日预期差诊断（`sentiment_deduction_review.py --review <DATE>`）
- 复盘当天盘面前，**必须先回看前一日收盘封存的推演剧本**，对照今日 `09:25 / 09:45` 实际盘口与 `15:00` 收盘终局，明确回答：
  1. **哪里印证了昨日推演？**
  2. **哪里出现了正向超预期（`POS_SURPRISE`）或负向不及预期（`NEG_SURPRISE`）？**
  3. **若存在推演偏差，根因出在哪个维度（如 `FAKE_BOT` 假出清、权重抽血、还是午后资金断流）？**

### Step 1：竞价三切片资金底牌（`09:20 → 09:24 → 09:25`，数据源 `market_data1.auction_snapshot_v2`）
- **全场竞价温度与封单**：`Up%`、`Med%`、非 ST 封涨停数及 **`09:24` 总封涨单（亿）**、非 ST 核跌停数及 **`09:24` 总核跌压单（亿）**、竞价匹配额；
- **昨涨停 5 分钟变脸温度计（核心先行指标！）**：
  - `撤单率`（`09:20→09:25` 回撤 `≤ -3pp` 占比）：健康主升常 `< 45%`，**冲破 `65%~75%` 且抢筹（`≥+2pp`）归 `0` 即为先手撤退强警报**；
  - **高标最后 60 秒偷撤单**（`09:24 → 09:25` 骤撤 `≥ 5~8pp`）：识破“09:20–09:24 挂假涨停骗散户排单、最后 1 分钟抽单砸开”；
  - **前任总龙头挂尸核跌停**：检查 `09:25` 核跌停 Top3 是否出现前几日的空间总龙头（直接锁死场内格局意愿）。

### Step 2：开盘 15 分钟逐分钟演化与风格背离（`09:30 → 09:45`，数据源 `market_data1.stock_tick_v2`）
- 逐分钟打印：`Up%`、`Med%`、`主板 / 创业 / 科创`、**`Top50 大成交权重均幅`**、`背离 = Top50 - Med`、`昨涨停均幅`、实时 `LU / LD`、**当分钟成交增量（亿）**；
- 重点识别 3 种高危盘口结构：
  1. **缩量冲高买盘枯竭**：`09:33–09:35` 指数/上涨占比摸高，但每分钟成交增量较 `09:31–09:32` 腰斩 → 极易在 `09:35–09:37` 突然拐头；
  2. **致命抽血背离**：`Top50 - Med ≥ +3.5pp` 且 `Up45 < 55%`（大票硬拉抽血掩盖中小盘失血，午后易反噬闪崩，如 `2026-12-04`）；
  3. **深蹲真洗盘 vs 真退潮崩盘**：同样 `09:35→09:45` 下砸，看 `LD45`（`0` 跌停+昨涨停稳 `+3%`+新百亿板块封板 = 洗盘坑如 `11-30`；`LD45` 飙升+Top50 翻绿放量砸 = 真退潮如 `12-07`）。

### Step 3：开盘大成交资金取证（“到底是谁最早逆势扛旗、谁先开枪砸盘？”）
- **两段式接力体检**：
  - `09:30→09:35` 抢筹 Top10（按 `增量额 × 涨幅`）在 `09:35→09:45` 的**续涨家数与均值变化**（`≥ 7/10` 为真接力，转负说明拉上去没人接）；
  - `09:30→09:35` 砸盘 Top10（按 `增量额 × 跌幅`）在 `09:35→09:45` 的**反抽率**（`< 4/10` 说明恐慌无人敢抄底）；
- **一正一反实时 Lead-Lag 对称取证（严禁使用全天成交额反筛未来函数！）**：
  - **【正】谷底实时 Top50 逆势主动进攻大票先锋（`3a-正`）**：自动锁定早盘谷底分钟 `trough_c`，严格取 **`trough_c` 当下实时累计成交额 Top50**（剔除 `<5日` 新股与银行/电力/油气等防御跷跷板），按 `谷底涨幅 × 谷底实时额` 排名，并输出 **首次稳红秒点 / 首次破 `+2%` 秒点 / 09:45 续涨验证**，专抓 20cm/大容量逆势真先锋（如 `2026-12-08` `688795 摩尔线程`），严禁只盯 10cm 涨停池漏掉容量中军；
  - **【反-A】实时大票盘中主动反手砸盘元凶（`3b-反`）**：V 型反转日自动锚定 `09:30 → 谷底`（防止砸盘元凶被 09:45 反抽洗白），单边回落日锚定 `高点 → 09:45`，按 **`(区间末涨幅 - 区间高点) × 实时成交额`** 抓出高开/冲板后反手砸盘的真杀手（如 `2026-12-07` `神州数码`、`东华软件`）；
  - **【反-B】秒级最早砸穿 `-5%` 核按钮第一枪（`3c-反`）**：在实时大成交池（含昨日炸板 Top5 观察名单）中按首次破 `-5%` 精确秒点排序，揪出开盘 3~15 秒垂直核杀带崩情绪的第一枪（如 `2026-12-08` `09:30:03 东华软件`）。

### Step 4：连板高标、昨日炸板、昨日热板与四大族群演化（个股必须联合题材梯队）
- **真实连板高标**：用 `daily_kline_v1` 自算的真实连板高度，逐只列出昨日 `3B+`（及今日关键 `2B+`）高标的 **`20 → 24 → 25 | 31 → 35 → 45 | 收盘`** 全路径与题材归属；
- **昨日炸板重点追踪（防情绪地雷 + 测反包承接）**：不仅统计昨日全部炸板股的均值与大面率，还必须拉出 **昨日成交额 Top 5 炸板大票** 今日 `20 → 24 → 25 | 31 → 35 → 45 | 收盘` 全路径（看资金是在给套牢盘反包解套，还是借反抽直接核杀）；
- **昨日热板今日接力追踪（看主线延续还是集体退潮）**：提取昨日涨停聚集 Top 题材（`limit_up_detail_v1`）及昨日收盘热板（Redis `core:cache:data:hot_plates:<prev_day>` + `plate_members`），逐板块输出今日 **`09:25 → 09:35 → 09:45 → 收盘`** 的均幅与涨跌停分布；
- **四大族群总对照**：对比昨日 `2B+` / 昨日 `1B` / 昨日炸板 / 昨日跌停的 `25 → 45 → 收盘` 表现及日内大面率（`O→C ≤ -5%`），核实当前市场是**高标抱团、普涨共振、还是双杀退潮**。

### Step 5：盘中题材轮动与收盘/DDE 交叉核验
- 若为当日复盘，同步拉取 Redis `core:cache:data:hot_plates:<DATE>:sha256-*` 与 `limit_up_pool_today` 还原 `09:21 → 09:45 → 11:25 → 13:30 → 15:10` 题材切换与涨停池扩缩；
- 收盘后用 `daily_kline_v1` 与 `daily_dde_v1`（Top50 vs 其余个股净额、主力净买/净卖 Top5）交叉验证：盘中拉升是真增量进场，还是机构借拉升派发（如 `11-30 ~ 12-04` CPO 连续 5 天净卖出超 150 亿）。

### Step 6：情绪心理推演与次日可执行操作指导
- 明确给当前所处心理阶段定性（`狂热喂糖 / 先知撤退 / 诱多洗敬畏 / 天量派发 / 信仰崩塌踩踏 / 深冰点待修复`）；
- 给出次日 `09:25` 与 `09:45` 必盯的 **2~3 个具体风向标**，以及清晰的**总仓上限、买什么窗口、卖什么警报、绝对禁止项**。
