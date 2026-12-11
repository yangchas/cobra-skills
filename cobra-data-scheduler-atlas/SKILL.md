---
name: cobra-data-scheduler-atlas
description: >-
  Authoritative operational atlas of Cobra's data assets, third-party data feeds, storage topology
  (TDengine / Redis / core-data), time-driven guardiand scheduler orchestration, and dual email
  rendering pipelines (strategy emails vs market board reports). Use this skill whenever tracing
  intraday data chains, auditing TD/Redis tables, scheduling or modifying guardiand jobs, releasing
  tickd, or designing/fixing any email template or trigger.
---

# Cobra Data, Scheduler & Mail Atlas（数据资产、时间编排与邮件链路图谱）

本 Skill 汇总 Cobra 生产系统的**数据资产拓扑、三方源接入、时间驱动器（`guardiand`）编排与双邮件体系**。

> **防静态文档腐烂铁律**：排查线上状态、策略开关、表最新跨度或 `guardiand` 版本前，**先跑 2 秒只读自检脚本获取实时真相**，严禁盲信 Markdown 中的历史基准日期：
> ```bash
> /home/exedev/services/engine-next/shared/venv/bin/python \
>   /home/exedev/repos/.agents/skills/cobra-data-scheduler-atlas/scripts/inspect_live_state.py
> ```

按需深入对应参考手册（渐进披露）：

1. **数据资产与三方源**：[data-assets-and-third-party.md](./references/data-assets-and-third-party.md)
   - TDengine 四大生产库全表清单、真实起止跨度、字段单位、SQL 方言避坑
   - Redis 实时键命名空间与 TTL 规范
   - 三方数据源（Q2/`tickd`、BaoStock、开盘啦、`sync_market_history.sh`）抓取方式、刷新节奏与已知陷阱
2. **时间驱动器与运维发版**：[guardian-scheduler-and-phases.md](./references/guardian-scheduler-and-phases.md)
   - `guardiand` 12 阶段定义与全天事件时间轴（`01:00` → `18:30`）
   - 写库避碰铁律（`tickd` `09:45:59` 截停写库、`09:25:06` Redis 先写）
   - `guardiand` 校验平滑重启与 `tickd` C++ 原子软链发版命令
3. **双邮件体系与 UI 视觉规范**：[mail-pipeline-and-ui-spec.md](./references/mail-pipeline-and-ui-spec.md)
   - 策略邮件（`engine_core/strategy_engine/mailer.py`）vs 大盘看板邮件（`engine_core/email_board.py`）全天对照
   - 盘中完整数据链追踪（`08:45` → `09:26:00` → `09:46:05` → `17:35+`）
   - “量化交易桌指令单” UI Token 规范与策略邮件单测硬契约

---

## 核心速查铁律（每次动数据/调度/邮件必看）

- **唯一连接与运行环境**：
  - Python：`/home/exedev/services/engine-next/shared/venv/bin/python`
  - TDengine 配置：`/home/exedev/validation/operator-runs/taos-cfg`
  - Redis：`127.0.0.1:6379`（`db=0`，盘中缓存统一挂 `core:cache:data:*` + TTL）
  - 数据根目录：`CORE_DATA_ROOT=/home/exedev/core-data`
- **“两库一总账”边界**：
  - 历史事实 → **TDengine**；盘中实时与热缓存 → **Redis（必须带 TTL）**；每日盘前运行总账 → `/home/exedev/core-data/shadow_strategies/preopen_market_history/<YYYY-MM-DD>.json`。
  - 严禁在 `/home/exedev/core-data/` 额外自建磁盘缓存目录。
- **统一单仓运行（`C1708` 已合并归口）**：
  - 全量策略任务、`tickd` 源码以及 `auction_seal_facts` / `auction_report_0926` / `open_report_0935/0945` / `close_recap` / `night_recap` 全部统一运行于干净的 `/home/exedev/repos/engine_core`（`main` 分支）；所有开发改动必须在 `/home/exedev/repos/.worktrees/Cxxxx` 完成验收后再合入 `main`。
- **多因子数据时间窗死边界（`<= ~40` 个交易日铁律）**：
  - **远于 ~40 个交易日（`2026-10-09` 以前）根本没有完整多因子数据！** `stock_tick_v2` 五档盘口与 `auction_snapshot_v2` 竞价三切片（`09:20/09:24/09:25` 封撤单）始于 **`2026-10-09`**；连续多时间点 `hot_plates` 实时板块排名与主力净流入始于 **`2026-10-29`**（磁盘 `10-29~11-13` + TD `cold_hot_plates_archive` `11-13~至今` + Redis 当日）；PIT `plate_members` 版本快照始于 **`2026-11-01`**。更早的 `kaipanla_fenbi2`（`2026-01-05 ~ 2026-09-29`）只有裸逐笔成交价量，严禁提议在 `>40` 天窗口上做多因子或盘口演化回测，也严禁让老板消极等待 80~100 天。
- **关键实盘时序红线**：
  - `09:25:06`：`tickd` 先写 Redis `core:auction:full:0925`（~15ms），再写 TD `auction_snapshot_v2`（~09:25:12 落完）；
  - `09:26:00`：`c6_preopen_signal` 独立发竞价策略邮件（~3.9s 落箱），发信后尾置预热当天 `09:00` 新版 `plate_members` 到 Redis；
  - `09:45:59`：`tickd` 自动截停写 `market_data1.stock_tick_v2`；
  - `09:48:30`：`shadow_strategy_0946` 启动（避开 `tickd` `09:45:59` 写库与 `09:45:05~09:48:18` `intraday_45` 切片争抢），命中 Redis `plate_members` 缓存约 `6.8~14s` 完成。

---

## KPL 直连切换与邮件首屏规范（2026-12-11 `C1934–C1943` 固化）

- **KPL 数据源特性（`kpl-feeder.service`，替代 RabbitMQ）**：
  - KPL 仅推送约 `138` 只动态焦点/涨跌停/持仓股的 L1 五档盘口；非涨跌停、非停牌且有成交的普通活跃股由 `adapters._fill_missing_orderbook`（`C1935`）用即时 `px_milli` 安全兜底撮合（涨跌停与停牌继续严格拦截）。
  - `kpl_feeder_daemon.py`（`C1936`）启动及每 60s 自动把开启策略的隔夜持仓加入 `urgent_pk_codes` 订阅五档，并在 `hm_s >= 92500` 时将 `slot.main_net` 写入 `DataRecord.large_net`（`TD` `large_net_yuan`）。
  - `0920/0924/0925` 竞价三切片在 KPL 下 `amount_yuan` 与封单完整，`auction_net_yuan` / `main_net_yuan` 竞价阶段为 `0`（开盘后渐进到达，`C1934` 已兼容）。
  - `guardian-native/config.json` 全天 `kaipan_hot_*` 事件超时统一为 `25s`（`C1934 / C1939`）。
- **策略邮件首屏规范（`C1943`）**：
  - `09:46` 盘中邮件首屏置顶 **`锋利路由实盘指令`**（`router_v2_0_sharp`），以高对比度红/绿/琥珀大字显眼展示 **`买入 · 仓位 xx.x%`**、**`卖出 · 落袋`** 与 **`格局持有 · 昨日封板不卖`**；`17:35` 盘后 EOD 标题与排序优先 `router_v2_0_sharp` 并展示总仓位占比。
