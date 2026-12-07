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
- **关键实盘时序红线**：
  - `09:25:06`：`tickd` 先写 Redis `core:auction:full:0925`（~15ms），再写 TD `auction_snapshot_v2`（~09:25:12 落完）；
  - `09:26:00`：`c6_preopen_signal` 独立发竞价策略邮件（~3.9s 落箱），发信后尾置预热当天 `09:00` 新版 `plate_members` 到 Redis；
  - `09:45:59`：`tickd` 自动截停写 `market_data1.stock_tick_v2`；
  - `09:48:30`：`shadow_strategy_0946` 启动（避开 `tickd` `09:45:59` 写库与 `09:45:05~09:48:18` `intraday_45` 切片争抢），命中 Redis `plate_members` 缓存约 `6.8~14s` 完成。
