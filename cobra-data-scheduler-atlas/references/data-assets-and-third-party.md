# Cobra 数据资产、三方数据源、刷新频率与存储图谱

所有表名与跨度均经生产 TDengine（`/home/exedev/validation/operator-runs/taos-cfg`）与 Redis（`127.0.0.1:6379`）实测核验（基准日期 `2026-12-06`）。

---

## 一、TDengine 生产四库资产清单

> **TDengine SQL 方言避坑**：
> - 查时间起止用 `FIRST(ts), LAST(ts)`，**禁用 `MIN(ts)/MAX(ts)`**；
> - 严禁在 3 亿行级的 `market_data1.stock_tick_v2` 上跑全表 `COUNT(*)`；
> - `COUNT(DISTINCT symbol)` 与多聚合混写常报错，复杂分组先按子表/日期拉回 Python 处理。

### 1. `market_data1`（C++ `tickd` 实时行情与竞价快照库）
| SuperTable | 实测时间跨度 | 写入方与频率 | 关键字段与单位 | 已知陷阱与约定 |
| :--- | :--- | :--- | :--- | :--- |
| `stock_tick_v2` | `2026-10-08 ~ 至今`（Window A） | `tickd` 实时消费 RabbitMQ/Q2 写入（约 3 秒 1 帧） | `px_milli/pc_milli/o/h/l/ap1..5/bp1..5`（**毫元 `÷1000`**）；`amt_yuan`（**元**）；`vol_units/av1..5/bv1..5`（**手 = 100 股**） | 1. **`09:45:59` 自动截停写库**以释放盘中写压；<br>2. 每天有 10%~15%（515~772 只）股票缺失 `09:25:00+` 尾 Tick，须用 `09:24:30~09:24:59` 撮合 Tick + `min(px*bv1, px*av1)*100//1000` 兜底（`TDReader.read_ticks` 已在 `C1697` 内置） |
| `auction_snapshot_v2` | `2026-10-08 ~ 至今` | `tickd` 在 `09:20:03` / `09:24:10` / `09:25:06` 写全市场（~5,224 行，约 `09:25:12` 落完） | `px_milli`, `chg_bp`, `match_amt_yuan`, `rest_bid_amt_yuan`, `rest_ask_amt_yuan`, `limit_state`, `auction_tag` | **关键坑**：对缺失 `09:25:00+` 尾 Tick 的 ~533 只票，此表 `px_milli/chg_bp` 为 `NULL`（仅 `match_amt_yuan` 非零）且无 `ap1/av1/pc_milli`，**不可直接拿它替代 `stock_tick_v2` 给选股器** |

### 2. `stock_tick_history_2026`（历史裸逐笔分笔归档库 — 严禁误作多因子窗口！）
| SuperTable | 实测时间跨度 | 来源 | 用途与硬边界警告 |
| :--- | :--- | :--- | :--- |
| `kaipanla_fenbi2` | `2026-01-05 ~ 2026-09-29` | 历史开盘啦分笔归档 | **仅含裸逐笔成交 `(ts, px_milli, vol_lots, row_amt_yuan)`**；**无** L1 五档挂单、**无** `09:20/09:24` 竞价封撤单切片、**无**多时间点 `hot_plates` 板块资金流、**无** PIT `plate_members` 快照（**严禁提议用此表做多因子或市场演化回测！**） |
| `original_stock_tick_v2` | 历史原始备份 | 归档备份 | 一般研究不直接查，优先用 `market_data1.stock_tick_v2` |

### 3. `core_data`（日线、因子、涨停梯队与参考快照总账）
| 表 / SuperTable | 实测时间跨度 | 写入/更新节奏 | 用途 |
| :--- | :--- | :--- | :--- |
| `daily_kline_v1` | `2026-05-12 ~ 至今` | 盘后 `15:05` + `17:40/17:50/18:30` BaoStock 补齐 + `08:35` 盘前健康巡检 | 宏观 B1、20 日位置 `pos20`、EOD 结算、本地刹车片偏离度 |
| `daily_dde_v1` | `2025-06-27 ~ 至今` | 盘后同步 | 主力净流入 `ddje`（五支柱基准 `dde1_pct_prev`） |
| `chip_indicators_v1` | `2026-05-12 ~ 至今` | `17:40` `chip_peak_postclose` | 筹码获利盘 `profit_ratio` |
| `price_volume_indicators_v1` | `2026-05-12 ~ 至今` | `17:40` `price_volume_postclose` | `ma20` 等量价指标 |
| `adjust_factor_v1` | `2026-11-08 ~ 至今` | `17:40` `adjust_factor_postclose` | 复权因子 |
| `limit_up_detail_v1` / `ladder_daily_v1` | `2026-09-24 ~ 至今` | 盘后归档 | 连板明细、涨停原因板块、梯队归档 |
| `cold_hot_plates_archive` | `2026-11-13 ~ 至今`（配合磁盘 `/home/exedev/core-data/hot_plates` 连续多时点始于 **`2026-10-29`**） | 盘后归档当日 Redis `hot_plates` 多时点快照 | 开盘啦多时间点实时板块排名、强度、`raw_fields[6]` 主力净额、`raw_fields[12]` 5分钟边际净额 |
| `reference_snapshot_versions` + `*_latest` | 滚动多版本 `ACTIVE`（`plate_members` PIT 版本始于 **`2026-11-01`**） | 通过 `ReferenceSnapshotStore` 强校验（行数 + SHA-256）写入 | 下表详述 4 个核心参考数据集 |

#### `core_data` 参考快照（`ReferenceSnapshotStore`）实测刷新节奏
| Dataset | 当前行数 | 来源 | 实测刷新节奏 | 消费与缓存注意 |
| :--- | :---: | :--- | :--- | :--- |
| `plate_members` | ~88,910 | `kaipan_getHisPlateIds` | **交易日多次刷新**：`09:00:34`、`11:30`、`11:45`、`15:00`、`15:20`、`15:40`、`17:45`、`19:30` | TD 直接拉全量需 `15.7~18.2s`；`TDReader.read_members` 已走 Redis `core:cache:data:plate_members:{version}`（24h TTL，`0.36s`），由 `09:26` 发信后尾置预热当天 `09:00` 版本 |
| `stock_static` | ~5,225 | `baostock_stock_basic` | **每个交易日 `08:50` 刷新**（`C1707/C1708` 已设 `dataset_refresh_days={"stock_static": 1}`，1 次 BaoStock 调用实测耗时 ~`68.5s`，窗口超时 `901s`） | 含最新 `name`、`is_st`、`listing_date`；实盘 4 入口优先读 TD `as_of -> latest`（`0.47s`），彻底消除周中新 ST 盲区 |
| `plate_registry` | ~709 | 板块字典 | 低频更新 | 板块代码→名称与 `THEME/NICHE` 分类 |
| `stock_listing` | 全市场 | 上市日期快照 | 随静态更新 | 过滤新股上市首日规则 |

### 4. `stock_market_history_2026`（龙虎榜与重点监控库）
| SuperTable | 实测时间跨度 | 同步方式与频率 | 已知陷阱 |
| :--- | :--- | :--- | :--- |
| `dragon_tiger_daily_v2` | `2026-05-29 ~ 至今` | `08:45` `preopen_market_history_0845` 调 `sync_market_history.sh` 同步 | `dt_s3_seat_follow` 上榜成交额与净买入占比来源 |
| `dragon_tiger_seats_v1` | `2026-05-29 ~ 至今` | 同上 | 优质席位（`PREMIUM_SEATS`）、拉萨/毒性席位（`TOXIC_SEATS`）、机构席位标签 |
| `key_monitoring_period_v1` | `2026-05-15 ~ 2026-11-13` | 同上（**TD 归档滞后**） | **重要**：实盘 `load_preopen_market_history` 会额外直连开盘啦实时接口 `get_key_monitoring_stocks()` 合并，历史 PIT 回测时关闭该实时合并 |

---

## 二、Redis 实时层命名空间（`127.0.0.1:6379`）

| Key 前缀 | 写入方 | 用途 | TTL / 注意 |
| :--- | :--- | :--- | :--- |
| `q2:<symbol>` | `tickd` | 实时个股最新盘口与竞价锚点（~5,228 键） | 盘中实时覆盖 |
| `core:auction:full:<date>:0920\|0924\|0925` (+ `:meta`) | `tickd` | 全市场竞价快照（`09:25:06` **先写 Redis 仅 15ms**，再写 TD） | 供 `auction_seal_facts_0926` / `auction_report_0926` 秒读，防 TD 竞态 |
| `core:cache:data:plate_members:{version}` | `TDReader.read_members` | gzip 压缩的 `plate_members` JSON，按 TD `(version, sha256, row_count)` 强校验 | `EX=86400`（24h），`09:26` 发信后自动预热 |
| `core:cache:data:*` / `core:view:*` | `engine_core` 采集任务 | 当日热板、涨停池、盘中检查点、封单事实视图 | 自动过期，不落持久磁盘 |
| `core:mail:sent:*` | `report_mailer` | 大盘报告邮件去重键（策略邮件另用本地 `shadow_mail/delivery.sqlite3`） | 防止重试重复发信 |

---

## 三、三方数据源与本地总账总览

| 三方数据源 | 获取途径 / 脚本 | 频率 | 供谁消费 |
| :--- | :--- | :--- | :--- |
| **实时行情源（RabbitMQ → Q2）** | C++ `tickd.service` 消费 | 盘中持续（3s/帧，`09:45:59` 停写 TD） | 全盘竞价报告、开盘报告、策略 Tick 切片 |
| **开盘啦 API** | `kaipanla_plate`（`/home/exedev/validation/stock-chaos-api/src/src`） | 盘前 `08:15` / `08:45`（重点监控）、盘中高频（热板/涨停池）、每日多轮（`plate_members`） | 板块成分、热板、涨停池、实时重点监控 |
| **BaoStock** | `legacy_baostock_probe` / `daily_kline_close` | 盘后 `17:30~18:30` 重试抓取 + `08:35` 盘前补缺 | `daily_kline_v1`、复权因子、`stock_static` |
| **龙虎榜历史同步** | `/home/exedev/validation/stock-chaos-market-history-2026/sync_market_history.sh` | 每日 `08:45` `preopen_market_history_0845` | `dragon_tiger_daily_v2` / `dragon_tiger_seats_v1` |
| **每日盘前唯一运行总账** | `/home/exedev/core-data/shadow_strategies/preopen_market_history/<YYYY-MM-DD>.json` | 每日 `08:45` 生成（~15 KB） | `09:26`、`09:46`、`18:10` 统一只读（重点监控、刹车片偏离、龙虎榜席位标签） |
| **策略影子账本目录** | `/home/exedev/core-data/shadow_strategies/` | `strategies.json`、`macro_regime_history.jsonl`、`<name>.json/.jsonl/.eod.jsonl`、`daily_summary/<date>.json` | 策略状态持久化与 `close_recap` 尾部摘要 |
