# 双邮件体系：触发、数据链、内容契约与 UI 设计规范

系统存在**两套完全独立的邮件渲染与发送体系**，修改前必须先分清目标属于哪一套：

---

## 一、全天邮件总对照表

| 体系 | 代码入口 | 启用时段（ON） | 停用时段（OFF） | 收件人策略与去重 |
| :--- | :--- | :--- | :--- | :--- |
| **A. 策略交易邮件** | `/home/exedev/repos/engine_core/src/engine_core/strategy_engine/mailer.py` | `09:26:00` 竞价预判<br>`09:46:05` 盘中确认<br>`17:35+` 盘后复盘 | `09:32:10` V1 开盘（`v1_h3_cont_2m` 已退役 + 硬跳过） | 仅允许 `RECIPIENT = '412826313@qq.com'`；独立 SQLite 去重 `core-data/shadow_mail/delivery.sqlite3`（带 `X-Core-Report-SHA256`） |
| **B. 大盘/板块行情报告** | `/home/exedev/repos/engine_core/src/engine_core/email_board.py` | `09:26:30` 竞价全景 V6<br>`09:35:10` 开盘速览<br>`09:45:30` 09:45 板块<br>`17:40:00` 收盘复盘<br>`01:00:00` 隔夜复盘 | `09:32:10`、`09:40:10` | `report_mailer` + Redis `core:mail:sent:*`；`close_recap` 尾部自动挂载 `shadow_strategies/daily_summary/<date>.json`（已按 `email=true` 过滤，不泄漏静默策略） |

---

## 二、策略邮件盘中完整数据链与声明式开关契约（C1701–C1706）

- **声明式元数据驱动**：`StrategySpec`（`engine.py`）显式声明 `display_name`、`short_name`、`mail_slots`、`sell_time_label`、`data_needs`、`uses_ice_gate`、`uses_sector_funnel`、`strict_buy_quotes`、`strict_execution_fallback`、`portfolio_sleeve`、`supports_dt_cooldown`；`adapters.py`、`cli.py`、`mailer.py`、`unified_portfolio.py` 全部由元数据与 `strategies.json` 驱动。
- **三态运行 + 配置化发信与静默跳过**：
  - 每个策略支持 `"enabled": true/false`、`"mode": "drain"`（只卖不买清仓过渡态，卖空后次日自动 0 查询静默退出）与 `"email": bool`（设 `false` 时后台静默记账，**既不进策略邮件也不进 `daily_summary` / `17:40 close_recap`**）；
  - 当子柱全设 `email: false` 而 `unified_ab50_dtcool0` 设 `enabled: true, email: true` 时，`09:26` 自动进入“统一组合早盘指令”模式正常发信（只展示属于 `unified` 的早盘买单与仓控/冷却信息）；
  - 当某一邮件档位无任何需展示策略时，**直接静默跳过发信（`email_status='skipped'`）且 0 次重 TD 查询**；策略关闭后其专属区块自动隐藏不渲染。

1. **`09:26:00` 竞价预判 (`build_auction_preopen_email`)**：
   - 输入：`load_live_auction_preopen_inputs`（按启用策略的 `data_needs` 按需拉取，全关时 0 次重 TD 查询）→ TD `daily_kline_v1` (90d) + `stock_tick_v2` (`09:24:30~09:25:05` 含撮合兜底) + TD `stock_static` (`as_of`) + 本地 `macro_regime_history.jsonl` + `preopen_market_history/<date>.json` + `unified_ab50_dtcool0.json`（仅在 `dt_s3` 启用且 `unified` 含 `dt_s3` 时判定 `dt_cooled_today`）。
   - 核心展示：深靛蓝报头（仅启用 `uses_ice_gate` 策略时展示冰点门控）→ 统一组合仓控条（按动态启用子柱渲染）→ 冷却警示条（仅 `dt_s3` 启用时展示）→ 监管/刹车片预警（仅非空时渲染 `core-block`）→ 三段式买单指令卡（`dt_s3` 冷却时自动变浅灰虚线“冷却跳过”卡）→ 2 列策略扫描矩阵（仅展示 `email=true` 策略）。
2. **`09:46:05` 盘中确认 (`build_intraday_shadow_email`)**：
   - 输入：`load_live_shadow_snapshot`（按启用策略的 `data_needs` 动态加载）→ TD `daily_kline_v1` (90d) + Redis 缓存的 `plate_members` (`0.36s`，仅 `uses_sector_funnel` 启用时加载) + TD `stock_static` (`as_of`) + `stock_tick_v2`（仅查启用策略所需切片，自动跳过退役或关闭策略的 `limit_up_detail_v1` 与多余 Tick 切片）。
   - 核心展示：**统一组合实盘指令**（动态适配 `pillars ∩ enabled`，皇家蓝左竖条三段卡，展示价格/来源柱子/仓位%/金额万）与**子柱原始信号对照**（仅展示 `email=true` 策略的细线账本行）分层去重 → 4 格大盘 KPI 遥测条 + 板块涨跌胶囊 + 选股漏斗（仅 `uses_sector_funnel` 策略启用时渲染）→ 候选观察细线账本 → 持仓对照细线账本。
3. **`17:35+` 盘后复盘 (`build_eod_shadow_email`)**：
   - 输入：`shadow-eod` 查当日 `daily_kline_v1` 收盘价结算启用策略 NAV → 更新 `macro_regime_history.jsonl` → 写 `daily_summary/<date>.json/.md`。
   - 核心展示：仅当存在 `email=true` 策略时发信；存在 `unified_ab50_dtcool0`（且 `email=true`）时标题自动前置 `统一组合`；正文首屏为 4 格明日宏观 KPI 条 + **统一组合 Hero 卡片**（浅蓝抬头 + 大号累计收益% + `最大回撤 MDD% / 可用现金 / 持仓市值` 3 列微网格 + 推导/持仓）→ 当前 `email=true` 子柱细线账本。

---

## 三、策略邮件 UI 视觉规范（“量化交易桌指令单”）与单测硬契约

任何对 `strategy_engine/mailer.py` 的视觉微调必须结合 `ui-ux-pro-max` + `frontend-design` 两段式审校，并**同时遵守以下设计 Token 与测试红线**：

### 1. 视觉 Token（适配 QQ 邮箱 / 微信 / Apple Mail 移动端与深色反色）
- **色彩**：报头深靛蓝 `#0F172A`（白字 + 3px 语义顶线）；外画布 `#EEF2F6`；主纸面 `#FFFFFF`（报头以下统一 `padding:14px 14px 12px` 绝不贴边）；A 股涨/买红 `#DC2626`；跌/防守绿 `#059669`；统一组合皇家蓝 `#1D4ED8`；真监管玫瑰红 `#FFF1F2/#9F1239`；刹车片/冷却琥珀 `#FFFBEB/#B45309`。**禁止回归旧版满屏 `#fff7ed/#ea580c` 橙色块或默认紫底徽章。**
- **字体**：正文无衬线栈 `-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif`（`15px`）；**仅代码与纯数字片段**使用 `ui-monospace,...;font-variant-numeric:tabular-nums`，严禁把 monospace 挂在整张中文卡片容器上。
- **层级**：可执行买单用**三段式指令卡**（顶行代码名称+语义胶囊 / 中行指标 / 底行浅灰执行条）；参考信号/候选观察/子柱复盘一律用**细线账本行**（`border-bottom:1px solid #E2E8F0`）。

### 2. 不可破坏的单测硬契约（`tests/test_strategy_engine.py` & `tests/test_unified_portfolio.py`）
- **严禁出现 `<table` 和 `<pre>`**（纯 `<div>` + inline CSS flexbox + `@media only screen and (max-width:480px)`）；
- 必须保留：`font-size:15px`、`max-width:600px`、`@media`、`display:flex`、空买点 `无买点 ｜ 策略未触发` + `dashed` 边框；
- `class="core-block"` 仅在预警非空时输出；HTML 中绝不出现 `sender-info`、收件人邮箱、`09:26/c6/v1` 邮件正文不含 `str(msg['Subject'])`；
- 股票代码与名称之间**禁止插截断标签**（必须保持 `f"{symbol} {name}"` 文本连续以通过精确子串断言）；
- 保留纯文本 `lines` 契约与所有断言关键词（`冰点门控:`、`真监管 · 重点监控`、`⚠️ 刹车片 · 偏离撞线`、`临近冲线:`、`统一组合仓控`、`dt_s3 连日冷却`、`dt连日冷却跳过`、`今日候补观察（未买入）`、`09:25→09:45`、`归一化分`、`09:45成交额`、`昨日基因`、`板块池`、`精选 Top5`、`最大回撤 MDD%`、`持仓市值`、`多策略推导线与仓位`）；
- **发测试预览邮件须知**：发带 `[测试预览]` 前缀样本邮件到 `412826313@qq.com` 时，使用真实 `CORE_DATA_ROOT=/home/exedev/core-data`（因 `.mail_enabled` 门控在主目录下），不同前缀自动生成独立 SHA-256 哈希，不会撞车实盘发信。
