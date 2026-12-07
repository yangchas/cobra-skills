# `guardiand` 时间驱动编排与 `tickd` 发版运维手册

---

## 一、`guardiand` 12 交易日阶段定义

配置路径：`/home/exedev/core-data/guardian-native/config.json`（当前基线 `config_version=68`，`C1708` 已将全部 handler 统一归口至 `/home/exedev/repos/engine_core`）。

| Phase | 时间窗 | 核心职责 |
| :--- | :--- | :--- |
| `NIGHT` | `00:00–08:00` | `01:00` 隔夜复盘报告（`night_recap`） |
| `PRE_MARKET` | `08:00–09:15` | `08:15` 热板基线、`08:35` 盘前数据体检、`08:45` 龙虎榜/重点监控/刹车片同步、`09:00` 板块成分刷新 |
| `AUCTION` | `09:15–09:25` | `09:15` 竞价守望、`09:20:03` / `09:24:10` 竞价快照校验、`09:21` 热板与涨停池 |
| `AUCTION_END` | `09:25–09:30` | `09:25:06` `tickd` 先写 Redis 再写 TD、`09:26:00` 策略竞价邮件（含缓存预热）、`09:26:05` 封单事实、`09:26:30` 竞价全景报告 |
| `OPEN` | `09:30–09:45` | `09:35:10` 开盘速览报告、每 3 分钟 `intraday_33/36/39/42/45` 切片 |
| `INTRADAY_AM` | `09:45–11:30` | `09:45:30` 09:45 板块报告、**`09:45:59` `tickd` 停写 TD**、`09:48:30` 策略盘中确认汇总 |
| `MIDDAY_BREAK` ~ `CLOSE_AUCTION` | `11:30–15:00` | 午间板块刷新与尾盘集合竞价 |
| `CLOSE` | `15:00–15:30` | `15:05` 收盘标记/日 K 线/涨停池、`15:10` 热板、`15:20` 收盘涨停确认 |
| `POST_MARKET` | `15:30–24:00` | `17:35` `baostock_probe_1730` → `shadow_strategy_eod_1525`（策略复盘）、`17:40` 筹码/量价/复权/`close_recap`、`17:50/18:30` BaoStock 重试与全链巡检 |

---

## 二、关键盘中事件编排与避碰红线

| 时间 | 事件 ID | 状态 | 依赖 | 实际运行代码仓 | 关键约束 / 避碰红线 |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `08:45:00` | `preopen_market_history_0845` | ON | `preopen_check_0835` | `engine_core` | 生成当天唯一 `preopen_market_history/<date>.json`（耗时 ~110s） |
| `08:53:00` | `static_data_refresh_0850` | ON | 无 | `engine_core` | `dataset_refresh_days={"stock_static": 1}` 每日刷新 ST/名称（`C1707/C1737/C1746` 独立锁隔离），`plate_members` 保持 7 天/新股触发 |
| `09:25:10` | `auction_0925_check` | ON | 无 | `engine_core` | 检查 `tickd` `09:25:06` Redis 快照就绪 |
| `09:26:00` | `c6_preopen_signal` | ON | **无**（`C1699` 已解绑） | `engine_core` | 距 `tickd` `09:25:12` 落完留足 48s；约 `3.9s` 发完邮件，随后尾置预热当天 `09:00` `plate_members` 到 Redis（`C1700`） |
| `09:26:05` | `auction_seal_facts_0926` | ON | — | `engine_core` | 读 Redis `core:auction:full:0925`，`C1693` 已修复零成交与尾段兜底 |
| `09:26:30` | `auction_report_0926` | ON | — | `engine_core` | 竞价全景报告 V6 |
| `09:32:10` | `v1_open_signal_0932` / `open_report_0932` | **OFF** | — | — | 均已停用；`cli._v1_open` 另带停发硬保护 |
| `09:35:10` | `open_report_0935` | ON | — | `engine_core` | 大盘开盘速览报告 |
| `09:45:30` | `open_report_0945` | ON | — | `engine_core` | 大盘 09:45 板块报告 |
| `09:48:30` | `shadow_strategy_0946` | ON | 无 | `engine_core` | **严禁早于 `09:48:00`**（必须等 `tickd` `09:45:59` 停写 `stock_tick_v2` 且避开 `intraday_45` 峰值以防 TD 写读争抢和 `0x073a` OOM）；命中预热缓存后约 `6.8~14s` 完成 |
| `17:35:00` | `shadow_strategy_eod_1525` | ON | `baostock_probe_1730` | `engine_core` | 等当日日 K 收盘价入库后结算 NAV、更新 `macro_regime_history.jsonl` 并写 `daily_summary`（实测约 `18:25` 随 probe 触发） |
| `17:40:00` | `close_recap` | ON | — | `engine_core` | 收盘大报告，尾部自动读取 `shadow_strategies/daily_summary/<date>.json`（已按 `email=true` 过滤） |

### 调度修改 4 条铁律
1. 任何对 `/home/exedev/core-data/guardian-native/config.json` 的改动必须**派卡执行**，先备份至 `/home/exedev/fw/evidence/Cxxxx/config.json.bak` 并递增 `config_version`。
2. **禁止让实时发信任务串行依赖无关重型任务**（避免重演 `c6_preopen_signal` 被 `auction_report_0926` 绑架 52 秒的事故）。
3. **禁止在 `09:45:59` 之前启动重型 TDengine 读任务**（防与 `tickd` 写库冲突）。
4. 策略与行情报告不要在同一秒扎堆抢 TD 连接。

---

## 三、标准上线与重启命令（SOP 原样复制执行）

### 1. `guardiand` 校验与平滑重启
```bash
# 1. 校验（注意：位置参数，不是 --config）
/home/exedev/core-data/guardian-native/guardiand validate /home/exedev/core-data/guardian-native/config.json

# 2. 发送 SIGTERM，由 supervisor.sh 自动拉起新进程
OLD_PID=$(pgrep -f "/home/exedev/core-data/guardian-native/guardiand run" | head -n 1)
kill -TERM "$OLD_PID"
sleep 3

# 3. 核验新 PID 与 heartbeat.json 中的 config_version / config_hash
ps aux | grep "guardian-native/guardiand" | grep -v grep
cat /home/exedev/core-data/guardian-native/state/heartbeat.json
```

### 2. C++ `tickd` 编译、自检与原子软链发版
```bash
# 1. 在主仓编译并运行完整自检（必须带 CORE_DATA_ROOT 且用 bash 执行）
cd /home/exedev/repos/engine_core/native/tickd
CORE_DATA_ROOT=/home/exedev/core-data bash make.sh --full --self-test

# 2. 发布到带日期标签的独立 release 目录（旧版保留可秒回滚）
REL=/home/exedev/services/tickd/releases/$(date +%Y%m%d)_<tag>
mkdir -p "$REL/content/bin"
cp build/tickd "$REL/content/bin/tickd"
ln -sfn "$REL" /home/exedev/services/tickd/current.new
mv -Tf /home/exedev/services/tickd/current.new /home/exedev/services/tickd/current

# 3. 重启服务并核验 preflight 日志
sudo systemctl restart tickd
systemctl status tickd --no-pager
journalctl -u tickd -n 20 --no-pager   # 确认 redis=ok | tdengine=ok | source=ok
```
